# tui/screens/workspace.py

import json
import httpx
import asyncio
from pathlib import Path
from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Static
from textual.containers import Vertical
from textual import on, work, events
from textual.widgets import Input

from tui.widgets.activity import ActivityLog, SplashBlock
from tui.widgets.command import CommandInput
from tui.widgets.task_dialog import TaskDialog
from tui.widgets.suggestion import CommandSuggestionPanel
from tui.widgets.status_bar import StatusBar

from tui.command_router import CommandRouter, ParsedCommand
from tui.config import (
    get_saved_key,
    get_saved_model,
    save_model,
    save_key,
    get_saved_agent,
    save_agent,
    get_supported_models,
    save_supported_models
)
from tui.screens.session_start import SessionStartScreen
from tui.screens.session_load import SessionLoadScreen
from tui.screens.configuration import ConfigurationScreen
from tui.screens.agent_create import AgentCreateScreen
from tui.screens.session_branch import SessionBranchConfirmation
from tui.screens.memory_alignment import MemoryAlignmentScreen



class TerminalScreen(Screen):
    """
    Main terminal screen.
    Displays streaming activity logs and a persistent command input.
    Operates as an HTTP client communicating with the SCTX backend.
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
    ]

    def __init__(self, session_id: str = "", agent_id: str = "", model: str = ""):
        super().__init__()
        self.session_id = session_id or None
        self.agent_id = agent_id or None
        self.model = model or None
        self.router = CommandRouter()
        self._last_analytics = None
        self._skip_suggestions = False
        self.cached_agents = []
        self.session_agents = []

        # Temporary config values for session setup
        self.temp_model = "gemini"
        self.temp_key = None
        self.temp_agent_id = None
        self.session_name = None

    def update_status_bar(self, state: str = "active") -> None:
        """Sync local state variables to the StatusBar widget."""
        try:
            bar = self.query_one(StatusBar)
            bar.session_name = self.session_name
            bar.agent_id = self.agent_id
            bar.model = self.model
            bar.state_indicator = state
        except Exception:
            pass

    def compose(self) -> ComposeResult:
        with Vertical(id="workspace-container"):
            yield StatusBar(id="status-bar")
            yield ActivityLog(id="activity-log")
            yield CommandSuggestionPanel(id="suggestion-panel")
            yield CommandInput(id="command-input")

    def on_mount(self) -> None:
        """Initialize session terminal and start continuous SSE activity log listener."""
        self.listen_activity_stream()
        self.query_one("#command-field").focus()
        self.check_active_session()
        self._fetch_agents_cache()

    @work
    async def check_active_session(self) -> None:
        """Initialize the terminal screen in a neutral, cold-start state."""
        log = self.query_one(ActivityLog)
        
        try:
            splash = log.query_one(SplashBlock)
        except Exception:
            splash = None

        # SCTX no longer automatically restores or starts session on launch
        self.session_id = None
        self.agent_id = None
        self.model = None
        self.session_name = None
        self.update_status_bar()

        info_text = self._get_splash_text()
        if splash:
            splash.update_info(info_text)
        
        log.add_message("SCTX ready. Please start a session or load an existing one.")

    def _get_splash_text(self) -> str:
        return (
            "No active session.\n\n"
            "Please configure and start a session:\n"
            "  /session start [\"name\"]        Start a new named session\n"
            "  /session resume               Resume a paused session\n"
            "  /configure                    Open configuration/setup screen\n"
            "  /help                         Show all commands"
        )

    @work
    async def listen_activity_stream(self) -> None:
        """Continuously listen to SSE activity stream from backend."""
        while True:
            try:
                async with httpx.AsyncClient() as client:
                    async with client.stream("GET", "http://127.0.0.1:8000/activity/stream", timeout=None) as response:
                        async for line in response.aiter_lines():
                            if line.startswith("data: "):
                                try:
                                    data = json.loads(line[6:])
                                    msg = data.get("message", "")
                                    self.query_one(ActivityLog).add_message(msg)
                                    
                                    # Capture latest task analytics message
                                    if "Task Analytics" in msg:
                                        self._last_analytics = msg
                                except Exception:
                                    pass
            except Exception:
                # Disconnected. Wait and retry.
                await asyncio.sleep(2.0)

    # ─── Command Handling ────────────────────────

    def _echo(self, raw: str) -> None:
        """Echo the user's typed command into the ActivityLog using the command-echo style."""
        log = self.query_one(ActivityLog)
        scroll = log.query_one("#activity-scroll")

        # Mute the previous most recent message
        existing = scroll.query(".activity-message--recent")
        for msg in existing:
            msg.remove_class("activity-message--recent")
            msg.add_class("activity-message")

        # Add new command echo message as most recent
        new_msg = Static(
            f"> {raw}",
            classes="command-echo activity-message--recent"
        )
        scroll.mount(new_msg)
        scroll.scroll_end(animate=False)

    @on(CommandInput.Submitted)
    def on_command(self, event: CommandInput.Submitted) -> None:
        """Parse and route commands from command input."""
        raw = event.value.strip()

        if not raw:
            return

        # Hide and clear suggestion panel
        panel = self.query_one("#suggestion-panel")
        panel.display = False
        panel.clear()

        # Echo the typed command first
        self._echo(raw)

        # Parse command
        cmd = self.router.parse(raw)

        # Dispatch command
        self._dispatch(cmd)

    @on(Input.Changed, "#command-field")
    def on_input_changed(self, event: Input.Changed) -> None:
        """Called when user types in the input field."""
        if self._skip_suggestions:
            self._skip_suggestions = False
            return

        val = event.value
        panel = self.query_one("#suggestion-panel")

        if not val or not val.startswith("/"):
            panel.display = False
            panel.clear()
            return

        if val.startswith("/agent"):
            self._fetch_agents_cache()

        if val.startswith("/agent switch"):
            filter_text = val[len("/agent switch"):].strip()
            matches = []
            for agent in self.cached_agents:
                agent_id = agent["agent_id"]
                if not filter_text or agent_id.lower().startswith(filter_text.lower()):
                    matches.append({
                        "command": f"/agent switch {agent_id}",
                        "description": f"Model: {agent['model']} | Status: {agent['status'].capitalize()}"
                    })
            if matches:
                panel.display = True
                panel.update_matches(matches)
            else:
                panel.display = False
                panel.clear()
            return

        matches = self.router.get_suggestions(val)
        if not matches:
            panel.display = False
            panel.clear()
            return

        panel.display = True
        panel.update_matches(matches)

    def on_key(self, event: events.Key) -> None:
        """Capture global keystrokes for suggestion list navigation or active overlay control."""
        if hasattr(self, "active_overlay") and self.active_overlay:
            if event.key == "up":
                self.active_overlay.scroll_up()
                event.prevent_default()
                event.stop()
                return
            elif event.key == "down":
                self.active_overlay.scroll_down()
                event.prevent_default()
                event.stop()
                return
            elif event.key in ("pageup", "left"):
                self.active_overlay.scroll_page_up()
                event.prevent_default()
                event.stop()
                return
            elif event.key in ("pagedown", "right"):
                self.active_overlay.scroll_page_down()
                event.prevent_default()
                event.stop()
                return
            elif event.key in ("s", "S"):
                self.active_overlay.prompt_save_local()
                event.prevent_default()
                event.stop()
                return
            elif event.key == "escape":
                self.active_overlay.remove()
                self.active_overlay = None
                self.query_one(ActivityLog).add_message("Overlay dismissed.")
                event.prevent_default()
                event.stop()
                return

        panel = self.query_one("#suggestion-panel")
        if panel.display:
            if event.key == "up":
                panel.move_selection(-1)
                event.prevent_default()
                event.stop()
            elif event.key == "down":
                panel.move_selection(1)
                event.prevent_default()
                event.stop()
            elif event.key == "escape":
                panel.display = False
                panel.clear()
                event.prevent_default()
                event.stop()
            elif event.key == "enter" and panel.navigated:
                selected = panel.get_selected_command()
                if selected:
                    input_field = self.query_one("#command-field")
                    self._skip_suggestions = True
                    input_field.value = selected
                    input_field.cursor_position = len(selected)
                    panel.display = False
                    panel.clear()
                    event.prevent_default()
                    event.stop()

    def _dispatch(self, cmd: ParsedCommand) -> None:
        """Dispatch parsed command to the correct handler."""
        if cmd.verb == "quit":
            self.app.exit()
        elif cmd.verb == "freeform":
            self._cmd_freeform(cmd)
        elif cmd.verb == "task":
            self._cmd_task(cmd)
        elif cmd.verb == "agent":
            self._cmd_agent(cmd)
        elif cmd.verb == "session":
            self._cmd_session(cmd)
        elif cmd.verb == "episode":
            self._cmd_episode(cmd)
        elif cmd.verb == "artifact":
            self._cmd_artifact(cmd)
        elif cmd.verb == "align":
            self._cmd_align(cmd)
        elif cmd.verb == "analytics":
            self._cmd_analytics(cmd)
        elif cmd.verb == "log":
            self._cmd_log(cmd)
        elif cmd.verb == "back":
            self._cmd_back(cmd)
        elif cmd.verb == "help":
            self._cmd_help(cmd)
        elif cmd.verb == "unknown":
            self.query_one(ActivityLog).add_message(
                f"Unknown command: '{cmd.raw}'. Type '/help' for command reference."
            )
        elif cmd.verb == "":
            pass

    def _cmd_freeform(self, cmd: ParsedCommand) -> None:
        """Handle free-form task assignment."""
        if not self.session_id:
            self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
            return

        desc = cmd.raw.strip()
        # Submit to the active agent, the first agent in the session roster, or default agent
        if self.agent_id:
            agent_id = self.agent_id
        elif self.session_agents and "agent_id" in self.session_agents[0]:
            agent_id = self.session_agents[0]["agent_id"]
        elif self.model:
            agent_id = f"{self.model}_001"
        else:
            agent_id = "gemini_001"
            
        self.run_worker(self.submit_task(agent_id=agent_id, description=desc, context=""))

    # ─── Command Handlers ────────────────────────

    @work
    async def _cmd_task(self, cmd: ParsedCommand) -> None:
        """Handle task assignment command."""
        if not self.session_id:
            self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
            return

        if not cmd.args:
            # Open TaskDialog modal (thread safe)
            self.app.push_screen(
                TaskDialog(agent_id=self.agent_id),
                callback=self._on_task_submitted
            )
            return

        if len(cmd.args) < 2:
            self.query_one(ActivityLog).add_message(
                "Usage: task <agent_id> <description...>\nOr type 'task' without arguments to open dialog."
            )
            return

        target_agent = cmd.args[0]
        desc = " ".join(cmd.args[1:])
        await self.submit_task(agent_id=target_agent, description=desc, context="")

    async def submit_task(self, agent_id: str, description: str, context: str = "") -> None:
        """Submit task assignment request to SCTX backend."""
        self.update_status_bar("running")
        self.query_one(ActivityLog).add_message(f"Submitting task to agent '{agent_id}'...")
        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    "http://127.0.0.1:8000/tasks",
                    json={
                        "agent_id": agent_id,
                        "description": description,
                        "context": context
                    },
                    timeout=120.0
                )
                if r.status_code == 200:
                    data = r.json()
                    self.current_task_id = data.get("task_id")
                    self.query_one(ActivityLog).add_message(f"Task successfully assigned to '{agent_id}'.")
                else:
                    detail = r.text
                    try:
                        detail = r.json().get("detail", r.text)
                    except Exception:
                        pass
                    self.query_one(ActivityLog).add_message(
                        f"Error starting task: HTTP {r.status_code} - {detail}"
                    )
        except Exception as e:
            self.query_one(ActivityLog).add_message(f"Failed to connect to server: {e}")
        finally:
            self.update_status_bar("active")

    def _on_task_submitted(self, result: dict | None) -> None:
        """Called when TaskDialog closes."""
        if not result:
            return

        task = result["task"]
        context = result["context"]
        agent_id = result["agent_id"]

        # Clear activity log and submit the task
        self.query_one(ActivityLog).clear()
        self.run_worker(self.submit_task(agent_id=agent_id, description=task, context=context))

    @work
    async def _cmd_agent(self, cmd: ParsedCommand) -> None:
        """Handle agent listing, status queries, and configuration."""
        if not cmd.args:
            if self.session_id:
                self.query_one(ActivityLog).add_message(
                    "Usage: agent list\n       agent status\n       agent add\n       agent switch <agent_id>"
                )
            else:
                self.query_one(ActivityLog).add_message(
                    "Usage: agent set <agent_id>"
                )
            return

        sub = cmd.args[0].lower()
        if sub == "add":
            if not self.session_id:
                self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
                return
            self.app.push_screen(AgentCreateScreen(), callback=self._on_agent_created)
            return
        elif sub == "switch":
            if not self.session_id:
                self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
                return
            if len(cmd.args) < 2:
                self.query_one(ActivityLog).add_message("Usage: agent switch <agent_id>")
                return
            target_agent = cmd.args[1]
            await self._switch_active_agent(target_agent)
        elif sub in ("set", "create"):
            if len(cmd.args) < 2:
                self.query_one(ActivityLog).add_message("Usage: agent set <agent_id>")
                return
            new_agent_id = cmd.args[1]
            if self.session_id:
                self.agent_id = new_agent_id
                self.query_one(ActivityLog).add_message(f"Default agent ID configured to '{new_agent_id}'.")
            else:
                self.temp_agent_id = new_agent_id
                self.query_one(ActivityLog).add_message(f"Default agent ID configured to '{new_agent_id}' for next session.")
        elif sub == "list":
            if not self.session_id:
                self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
                return
            
            log = self.query_one(ActivityLog)
            log.add_message("Session Agent Roster:")
            first = True
            for agent in self.session_agents:
                if not first:
                    log.add_message("")
                first = False
                a_id = agent.get("agent_id")
                a_mod = agent.get("model")
                a_prov = agent.get("provider", "").capitalize()
                active_tag = " (active)" if a_id == self.agent_id else ""
                log.add_message(f"{a_id}{active_tag}")
                log.add_message(f"  provider: {a_prov}")
                log.add_message(f"  model: {a_mod}")
        elif sub == "status":
            if not self.session_id:
                self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
                return
            try:
                async with httpx.AsyncClient() as client:
                    r = await client.get("http://127.0.0.1:8000/session/current", timeout=5.0)
                    if r.status_code == 200:
                        sess = r.json()
                        if sess:
                            self.query_one(ActivityLog).add_message(f"Active Agent: {sess['agent_id']}")
                            self.query_one(ActivityLog).add_message(f"  Model:  {sess['model']}")
                            self.query_one(ActivityLog).add_message("  Status: Active")
                        else:
                            self.query_one(ActivityLog).add_message("No active session.")
                    else:
                        self.query_one(ActivityLog).add_message(f"Error fetching session: HTTP {r.status_code}")
            except Exception as e:
                self.query_one(ActivityLog).add_message(f"Failed to connect to server: {e}")
        elif sub == "swarm":
            if not self.session_id:
                self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
                return
            
            # Check if set is specified
            if len(cmd.args) > 1 and cmd.args[1].lower() == "set":
                if len(cmd.args) < 3:
                    self.query_one(ActivityLog).add_message("Usage: /agent swarm set <count>")
                    return
                try:
                    count = int(cmd.args[2])
                    if count <= 0:
                        raise ValueError()
                except ValueError:
                    self.query_one(ActivityLog).add_message("Error: Swarm max workers must be a positive integer.")
                    return
                
                try:
                    async with httpx.AsyncClient() as client:
                        r = await client.post(
                            f"http://127.0.0.1:8000/session/{self.session_id}/config",
                            json={"swarm_max_workers": count},
                            timeout=5.0
                        )
                        if r.status_code == 200:
                            data = r.json()
                            self.query_one(ActivityLog).add_message(f"[system] Swarm max workers set to {data['swarm_max_workers']}.")
                        else:
                            self.query_one(ActivityLog).add_message(f"Error setting configuration: HTTP {r.status_code} - {r.text}")
                except Exception as e:
                    self.query_one(ActivityLog).add_message(f"Failed to connect to server: {e}")
            else:
                try:
                    async with httpx.AsyncClient() as client:
                        r = await client.get(f"http://127.0.0.1:8000/session/{self.session_id}/config", timeout=5.0)
                        if r.status_code == 200:
                            data = r.json()
                            log = self.query_one(ActivityLog)
                            log.add_message("Active Swarm Configuration:")
                            log.add_message(f"  Max Workers: {data['swarm_max_workers']}")
                            log.add_message(f"  Strategy:    {data['swarm_strategy']}")
                        else:
                            self.query_one(ActivityLog).add_message(f"Error fetching configuration: HTTP {r.status_code}")
                except Exception as e:
                    self.query_one(ActivityLog).add_message(f"Failed to connect to server: {e}")
        else:
            self.query_one(ActivityLog).add_message(f"Unknown agent sub-command: '{sub}'.")

    def _on_agent_created(self, session_data: dict | None) -> None:
        if not session_data:
            return
        self.session_id = session_data["session_id"]
        self.agent_id = session_data["agent_id"]
        self.model = session_data["model"]
        self.session_agents = session_data.get("agents", [])
        self._fetch_agents_cache()
        
        log = self.query_one(ActivityLog)
        log.add_message(f"Active Agent: {self.agent_id}")

    @work
    async def _cmd_session(self, cmd: ParsedCommand) -> None:
        """Handle session start, details, and closing."""
        if not cmd.args:
            self.query_one(ActivityLog).add_message(
                "Usage: session start\n       session resume\n       session pause\n       session list\n       session current\n       session branch\n       session end"
            )
            return

        sub = cmd.args[0].lower()
        if sub == "start":
            if self.session_id:
                self.query_one(ActivityLog).add_message(f"Error: Session is already active: {self.session_id}")
                return
            # Extract session name if supplied
            name = " ".join(cmd.args[1:]).strip('"') if len(cmd.args) > 1 else ""
            self.app.push_screen(SessionStartScreen(prefilled_name=name), callback=self._on_session_started)

        elif sub == "resume":
            self.app.push_screen(SessionLoadScreen(), callback=self._on_session_resumed)

        elif sub == "pause":
            if not self.session_id:
                self.query_one(ActivityLog).add_message("Error: No active session to pause.")
                return
            await self._handle_session_pause()

        elif sub == "list":
            await self._handle_session_list()

        elif sub == "branch":
            parent_id = self.session_id or getattr(self, "_last_session_id", None)
            if not parent_id:
                self.query_one(ActivityLog).add_message("Error: No active or recent session to branch from.")
                return
            
            # If name is provided as argument
            if len(cmd.args) > 1:
                name = " ".join(cmd.args[1:]).strip('"')
                await self._handle_session_branch_api(name)
            else:
                parent_name = self.session_name or getattr(self, "_last_session_name", None) or parent_id
                self.app.push_screen(
                    SessionBranchConfirmation(parent_id=parent_id, parent_name=parent_name),
                    callback=self._on_session_branched
                )

        elif sub == "current":
            try:
                async with httpx.AsyncClient() as client:
                    r = await client.get("http://127.0.0.1:8000/session/current", timeout=5.0)
                    if r.status_code == 200:
                        sess = r.json()
                        if not sess:
                            self.query_one(ActivityLog).add_message("No active session on backend.")
                            self.query_one(ActivityLog).add_message("Configured temporary settings:")
                            self.query_one(ActivityLog).add_message(f"  Model:      {self.temp_model}")
                            has_key = "Configured" if self.temp_key else "Not Configured"
                            self.query_one(ActivityLog).add_message(f"  API Key:    {has_key}")
                            self.query_one(ActivityLog).add_message(f"  Agent ID:   {self.temp_agent_id or f'{self.temp_model}_001 (default)'}")
                        else:
                            self.session_id = sess["session_id"]
                            self.agent_id = sess["agent_id"]
                            self.model = sess["model"]
                            self.session_agents = sess.get("agents", [])
                            self._fetch_agents_cache()
                            self.update_status_bar()

                            self.query_one(ActivityLog).add_message("Current Active Session:")
                            self.query_one(ActivityLog).add_message(f"  Session ID: {sess['session_id']}")
                            self.query_one(ActivityLog).add_message(f"  Agent ID:   {sess['agent_id']}")
                            self.query_one(ActivityLog).add_message(f"  Model:      {sess['model']}")
                            self.query_one(ActivityLog).add_message(f"  Status:     {sess['status'].capitalize()}")
                    else:
                        self.query_one(ActivityLog).add_message(f"Error fetching session: HTTP {r.status_code}")
            except Exception as e:
                self.query_one(ActivityLog).add_message(f"Failed to connect to server: {e}")
        elif sub == "end":
            if not self.session_id:
                self.query_one(ActivityLog).add_message("Error: No active session to end.")
                return
            await self._handle_session_end()
        else:
            self.query_one(ActivityLog).add_message(f"Unknown session sub-command: '{sub}'.")

    def _on_session_started(self, session_data: dict | None) -> None:
        if not session_data:
            return
        self.session_id = session_data["session_id"]
        self.agent_id = session_data["agent_id"]
        self.model = session_data["model"]
        self.session_name = session_data.get("session_name")
        self.session_agents = session_data.get("agents", [])
        self._last_session_id = self.session_id
        self._last_session_name = self.session_name
        self._fetch_agents_cache()
        self.update_status_bar()
        
        log = self.query_one(ActivityLog)
        log.clear()
        log.add_message(f"Session started: {self.session_id}")
        log.add_message(f"  Name:  {self.session_name}")
        log.add_message(f"  Agent: {self.agent_id}")
        log.add_message(f"  Model: {self.model}")

    def _on_session_resumed(self, session_data: dict | None) -> None:
        if not session_data:
            return
        self.session_id = session_data["session_id"]
        self.agent_id = session_data["agent_id"]
        self.model = session_data["model"]
        self.session_name = session_data.get("session_name")
        self.session_agents = session_data.get("agents", [])
        self._last_session_id = self.session_id
        self._last_session_name = self.session_name
        self._fetch_agents_cache()
        self.update_status_bar()
        
        log = self.query_one(ActivityLog)
        log.clear()
        log.add_message(f"Session resumed and reactivated: {self.session_id}")
        log.add_message(f"  Name:  {self.session_name}")
        log.add_message(f"  Agent: {self.agent_id}")
        log.add_message(f"  Model: {self.model}")

    @work
    async def _on_session_branched(self, name: str | None) -> None:
        if not name:
            return
        await self._handle_session_branch_api(name)

    async def _handle_session_branch_api(self, name: str) -> None:
        """Call backend POST /session/branch endpoint."""
        log = self.query_one(ActivityLog)
        parent_id = self.session_id or getattr(self, "_last_session_id", None)
        if not parent_id:
            log.add_message("Error: No active or recent session to branch from.")
            return
            
        log.add_message(f"Branching session '{parent_id}' -> '{name}'...")
        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    "http://127.0.0.1:8000/session/branch",
                    json={
                        "parent_id": parent_id,
                        "session_name": name
                    },
                    timeout=15.0
                )
                if r.status_code == 200:
                    data = r.json()
                    child_id = data["session_id"]
                    
                    log.add_message(f"[system] Session successfully branched. New session paused: {child_id}")
                    
                    # Clear active session state since branching ends active sessions for that agent
                    self.session_id = None
                    self.agent_id = None
                    self.model = None
                    self.session_name = None
                    self.session_agents = []
                    self._fetch_agents_cache()
                    self.update_status_bar()
                    log.show_splash(self._get_splash_text())
                else:
                    detail = r.text
                    try:
                        detail = r.json().get("detail", r.text)
                    except Exception:
                        pass
                    log.add_message(f"Error branching session: {detail}")
        except Exception as e:
            log.add_message(f"Error: Failed to connect to server: {e}")

    async def _handle_session_pause(self) -> None:
        """Handle session pause command by calling backend API."""
        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    "http://127.0.0.1:8000/session/pause",
                    json={"session_id": self.session_id},
                    timeout=10.0
                )
                if r.status_code == 200:
                    self.session_id = None
                    self.agent_id = None
                    self.model = None
                    self.session_name = None
                    self.session_agents = []
                    self._fetch_agents_cache()
                    self.update_status_bar()
                    
                    log = self.query_one(ActivityLog)
                    log.show_splash(self._get_splash_text())
                    log.add_message("Session state paused. Workspace cleared.")
                else:
                    detail = r.text
                    try:
                        detail = r.json().get("detail", r.text)
                    except Exception:
                        pass
                    self.query_one(ActivityLog).add_message(
                        f"Failed to pause session: {detail}"
                    )
        except Exception as e:
            self.query_one(ActivityLog).add_message(f"Connection error: {e}")

    async def _handle_session_list(self) -> None:
        """Fetch and display SCTX sessions as a structured ASCII tree."""
        log = self.query_one(ActivityLog)
        log.add_message("Fetching all sessions...")
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get("http://127.0.0.1:8000/session/list?tree=true", timeout=10.0)
                if r.status_code == 200:
                    sessions = r.json()
                    if not sessions:
                        log.add_message("No historical sessions found.")
                        return
                    
                    log.add_message("")
                    log.add_message("Session Name                 Status")
                    log.add_message("────────────────────────────────────")
                    
                    # Format as tree
                    sessions_by_id = {s["session_id"]: s for s in sessions}
                    
                    children_map = {}
                    for s in sessions:
                        pid = s.get("parent_id")
                        children_map.setdefault(pid, []).append(s["session_id"])
                        
                    # Reverse children list to make them chronological
                    for pid in children_map:
                        children_map[pid].reverse()
                        
                    roots = [s for s in sessions if not s.get("parent_id") or s.get("parent_id") not in sessions_by_id]
                    roots.reverse()
                    
                    def print_node(node_id: str, prefix: str = "", is_last: bool = True):
                        node = sessions_by_id[node_id]
                        name = node.get("session_name") or f"Session {node_id}"
                        status = node.get("status", "unknown")
                        
                        # Format current node line
                        connector = "└── " if is_last else "├── "
                        node_prefix = prefix + connector if prefix else ""
                        log.add_message(f"{node_prefix}{name:<28} {status}")
                        
                        # Print children
                        children = children_map.get(node_id, [])
                        for idx, child_id in enumerate(children):
                            new_prefix = prefix + ("    " if is_last else "│   ")
                            print_node(child_id, new_prefix, idx == len(children) - 1)
                            
                    for idx, root in enumerate(roots):
                        print_node(root["session_id"], "", idx == len(roots) - 1)
                else:
                    log.add_message(f"Error fetching sessions: HTTP {r.status_code}")
        except Exception as e:
            log.add_message(f"Failed to connect to server: {e}")

    async def _handle_session_end(self) -> None:
        """Handle session end command by calling backend API."""
        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    "http://127.0.0.1:8000/session/end",
                    json={"session_id": self.session_id},
                    timeout=10.0
                )
                if r.status_code == 200:
                    self.session_id = None
                    self.agent_id = None
                    self.model = None
                    self.session_name = None
                    self.session_agents = []
                    self._fetch_agents_cache()
                    self.update_status_bar()
                    
                    log = self.query_one(ActivityLog)
                    log.show_splash(self._get_splash_text())
                    log.add_message("Session state cleared. You can start a new session.")
                else:
                    self.query_one(ActivityLog).add_message(
                        f"Failed to end session: HTTP {r.status_code}"
                    )
        except Exception as e:
            self.query_one(ActivityLog).add_message(f"Connection error: {e}")




    @work
    async def _cmd_analytics(self, cmd: ParsedCommand) -> None:
        """Handle analytics display command by hitting backend API."""
        if not self.session_id:
            self.query_one(ActivityLog).add_message("Error: No active session.")
            return

        log = self.query_one(ActivityLog)
        url = f"http://127.0.0.1:8000/session/{self.session_id}/analytics"
        if getattr(self, "current_task_id", None):
            url += f"?task_id={self.current_task_id}"

        try:
            async with httpx.AsyncClient() as client:
                r = await client.get(url, timeout=10.0)
                if r.status_code == 200:
                    data = r.json()
                    content = data.get("content", "")
                    # Prefix with [system] to render correctly
                    log.add_message(f"[system] {content}")
                else:
                    detail = r.text
                    try:
                        detail = r.json().get("detail", r.text)
                    except Exception:
                        pass
                    log.add_message(f"Error fetching analytics: HTTP {r.status_code} - {detail}")
        except Exception as e:
            log.add_message(f"Failed to connect to server: {e}")



    def _cmd_help(self, cmd: ParsedCommand) -> None:
        """Display command reference list dynamically grouped by category."""
        log = self.query_one(ActivityLog)
        log.add_message("Available Commands")
        log.add_message("──────────────────")
        
        by_category = {}
        for item in self.router.COMMANDS_METADATA:
            category = item.get("category", "Other")
            by_category.setdefault(category, []).append(item)
            
        categories_order = ["Session", "Task", "Agent", "Memory", "Utility"]
        for cat in categories_order:
            if cat in by_category:
                log.add_message(f"\n[{cat}]")
                for item in by_category[cat]:
                    log.add_message(f"  {item['command']:<25} - {item['description']}")
                    
        log.add_message("\nGlobal Keyboard Shortcuts:")
        log.add_message("  Ctrl+L                  - Clear ActivityLog")
        log.add_message("  Esc                     - Dismiss overlay / pop screen")
        log.add_message("  ?                       - Show keyboard help")

    def _cmd_back(self, cmd: ParsedCommand) -> None:
        """Handle back command on TerminalScreen, dismissing active overlay if present."""
        if hasattr(self, "active_overlay") and self.active_overlay:
            self.active_overlay.remove()
            self.active_overlay = None
            self.query_one(ActivityLog).add_message("Overlay dismissed.")
        else:
            self.query_one(ActivityLog).add_message("Already at root workspace.")

    def _cmd_log(self, cmd: ParsedCommand) -> None:
        """Handle log filtering, clearing, and restoring commands."""
        log = self.query_one(ActivityLog)
        if not cmd.args:
            log.add_message("Usage: /log filter <category>\n       /log clear\n       /log all")
            return

        sub = cmd.args[0].lower()
        if sub == "clear":
            log.clear()
            log.add_message("[system] ActivityLog cleared.")
        elif sub == "all":
            log.clear_filters()
            log.add_message("[system] All log filters cleared.")
        elif sub == "filter":
            if len(cmd.args) < 2:
                log.add_message("Usage: /log filter <system|agent|task|error|episode|artifact>")
                return
            category = cmd.args[1].lower()
            valid_categories = {"system", "agent", "task", "error", "episode", "artifact"}
            if category not in valid_categories:
                log.add_message(f"Error: Invalid category '{category}'. Available: {', '.join(valid_categories)}")
                return
            log.filter_by_category(category)
            log.add_message(f"[system] Log filtered by category: {category}")
        else:
            log.add_message(f"Unknown log sub-command: '{sub}'.")

    @work
    async def _cmd_episode(self, cmd: ParsedCommand) -> None:
        """Handle /episode commands."""
        if not self.session_id:
            self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
            return

        log = self.query_one(ActivityLog)
        
        if not cmd.args:
            log.add_message("Usage: /episode list\n       /episode view <episode_id>\n       /episode latest")
            return

        sub = cmd.args[0].lower()
        if sub == "list":
            log.add_message("Fetching episodes...")
            try:
                async with httpx.AsyncClient() as client:
                    r = await client.get(f"http://127.0.0.1:8000/episodes?session_id={self.session_id}", timeout=10.0)
                    if r.status_code == 200:
                        episodes = r.json()
                        if not episodes:
                            log.add_message("No continuity episodes recorded in this session.")
                            return
                        
                        log.add_message("")
                        log.add_message("ID         Timestamp            Type                   Preview")
                        log.add_message("─────────────────────────────────────────────────────────────────────────────")
                        for ep in episodes:
                            ep_id = ep["id"]
                            # Format created_at to be more readable
                            try:
                                dt = datetime.fromisoformat(ep["created_at"])
                                ts = dt.strftime("%Y-%m-%d %H:%M:%S")
                            except Exception:
                                ts = ep["created_at"][:19]
                            
                            content = ep.get("content") or {}
                            ep_type = content.get("type", "unknown")
                            summary = content.get("summary", "")
                            # Shorten preview to fit single line
                            preview = summary[:35] + "..." if len(summary) > 35 else summary
                            
                            log.add_message(f"{ep_id:<10} {ts:<20} {ep_type:<22} {preview}")
                    else:
                        log.add_message(f"Error fetching episodes: HTTP {r.status_code}")
            except Exception as e:
                log.add_message(f"Connection error: {e}")

        elif sub == "view":
            if len(cmd.args) < 2:
                log.add_message("Usage: /episode view <episode_id>")
                return
            episode_id = cmd.args[1]
            log.add_message(f"Fetching episode {episode_id}...")
            try:
                async with httpx.AsyncClient() as client:
                    r = await client.get(f"http://127.0.0.1:8000/episodes/{episode_id}", timeout=10.0)
                    if r.status_code == 200:
                        ep = r.json()
                        content = ep.get("content") or {}
                        log.add_message("")
                        log.add_message(f"[episode] Episode: {ep['id']}")
                        log.add_message(f"  Created At: {ep['created_at']}")
                        log.add_message(f"  Agent:      {ep['agent_id']}")
                        log.add_message(f"  Type:       {content.get('type', 'unknown')}")
                        log.add_message(f"  Summary:    {content.get('summary', '')}")
                        log.add_message("  Detail:")
                        detail_lines = content.get("detail", "").split("\n")
                        for line in detail_lines:
                            log.add_message(f"    {line}")
                    else:
                        log.add_message(f"Error fetching episode {episode_id}: HTTP {r.status_code} - {r.text}")
            except Exception as e:
                log.add_message(f"Connection error: {e}")

        elif sub == "latest":
            log.add_message("Fetching latest episode...")
            try:
                async with httpx.AsyncClient() as client:
                    r = await client.get(f"http://127.0.0.1:8000/episodes?session_id={self.session_id}", timeout=10.0)
                    if r.status_code == 200:
                        episodes = r.json()
                        if not episodes:
                            log.add_message("No episodes recorded in this session.")
                            return
                        # Last episode is the latest because they are sorted chronologically
                        latest_ep = episodes[-1]
                        content = latest_ep.get("content") or {}
                        log.add_message("")
                        log.add_message(f"[episode] Episode: {latest_ep['id']}")
                        log.add_message(f"  Created At: {latest_ep['created_at']}")
                        log.add_message(f"  Agent:      {latest_ep['agent_id']}")
                        log.add_message(f"  Type:       {content.get('type', 'unknown')}")
                        log.add_message(f"  Summary:    {content.get('summary', '')}")
                        log.add_message("  Detail:")
                        detail_lines = content.get("detail", "").split("\n")
                        for line in detail_lines:
                            log.add_message(f"    {line}")
                    else:
                        log.add_message(f"Error fetching episodes: HTTP {r.status_code}")
            except Exception as e:
                log.add_message(f"Connection error: {e}")
        else:
            log.add_message(f"Unknown episode sub-command: '{sub}'.")

    @work
    async def _cmd_artifact(self, cmd: ParsedCommand) -> None:
        """Handle /artifact commands."""
        if not self.session_id:
            self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
            return

        log = self.query_one(ActivityLog)
        
        if not cmd.args:
            log.add_message("Usage: /artifact list\n       /artifact view <path>")
            return

        sub = cmd.args[0].lower()
        if sub == "list":
            log.add_message("Fetching artifacts...")
            try:
                async with httpx.AsyncClient() as client:
                    r = await client.get(f"http://127.0.0.1:8000/artifacts?session_id={self.session_id}", timeout=10.0)
                    if r.status_code == 200:
                        artifacts = r.json()
                        if not artifacts:
                            log.add_message("No artifacts generated in this session yet.")
                            return
                        
                        log.add_message("")
                        log.add_message("Category      Path                               Size (B)   Modified")
                        log.add_message("────────────────────────────────────────────────────────────────────────────────")
                        for art in artifacts:
                            category = art["category"]
                            path = art["path"]
                            size = art["size"]
                            modified = art["modified_at"][:16] # Show YYYY-MM-DD HH:MM
                            log.add_message(f"{category:<13} {path:<34} {size:<10} {modified}")
                    else:
                        log.add_message(f"Error fetching artifacts: HTTP {r.status_code}")
            except Exception as e:
                log.add_message(f"Connection error: {e}")

        elif sub == "view":
            if len(cmd.args) < 2:
                log.add_message("Usage: /artifact view <path>")
                return
            path = cmd.args[1]
            log.add_message(f"Fetching artifact '{path}'...")
            try:
                async with httpx.AsyncClient() as client:
                    r = await client.get(
                        f"http://127.0.0.1:8000/artifacts/{path}",
                        params={"session_id": self.session_id},
                        timeout=10.0
                    )
                    if r.status_code == 200:
                        content = r.text
                        
                        # Render the custom scrollable overlay widget
                        from tui.widgets.artifact_view import ArtifactViewOverlay
                        
                        # Dismiss existing overlay if open
                        if hasattr(self, "active_overlay") and self.active_overlay:
                            self.active_overlay.remove()
                            
                        # Create and mount new overlay (visually covering ActivityLog absolutely)
                        overlay = ArtifactViewOverlay(filepath=path, content=content)
                        container = self.query_one("#workspace-container")
                        # Insert before suggestions panel
                        container.mount(overlay, before="#suggestion-panel")
                        self.active_overlay = overlay
                        
                        log.add_message(f"[artifact] Viewing artifact: {path}")
                    else:
                        detail = r.text
                        try:
                            detail = r.json().get("detail", r.text)
                        except Exception:
                            pass
                        log.add_message(f"Error fetching artifact: HTTP {r.status_code} - {detail}")
            except Exception as e:
                log.add_message(f"Connection error: {e}")
        else:
            log.add_message(f"Unknown artifact sub-command: '{sub}'.")

    def _cmd_align(self, cmd: ParsedCommand) -> None:
        """Handle /align command."""
        if not self.session_id:
            self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
            return
        
        self.app.push_screen(
            MemoryAlignmentScreen(session_id=self.session_id, agent_id=self.agent_id),
            callback=self._on_align_finished
        )

    def _on_align_finished(self, result: None) -> None:
        self.query_one(ActivityLog).add_message("[system] Returned from Memory Alignment workspace.")


    @work
    async def _fetch_agents_cache(self) -> None:
        """Populate cached_agents autocomplete suggestion list from active session's roster."""
        self.cached_agents = [
            {
                "agent_id": a.get("agent_id"),
                "model": a.get("model"),
                "status": "active" if a.get("agent_id") == self.agent_id else "idle"
            }
            for a in self.session_agents
        ]

    async def _switch_active_agent(self, agent_id: str) -> None:
        """Submit active agent switch request to the backend."""
        log = self.query_one(ActivityLog)
        log.add_message(f"Switching active agent to '{agent_id}'...")
        try:
            async with httpx.AsyncClient() as client:
                # Find agent details in roster
                target_model = None
                for a in self.session_agents:
                    if a.get("agent_id") == agent_id:
                        target_model = a.get("model")
                        break
                
                payload = {"agent_id": agent_id}
                if target_model:
                    payload["model"] = target_model

                r = await client.put(
                    "http://127.0.0.1:8000/session/agent",
                    json=payload,
                    timeout=10.0
                )
                if r.status_code == 200:
                    data = r.json()
                    self.agent_id = data["agent_id"]
                    self.model = data["model"]
                    self.session_agents = data.get("agents", [])
                    self._fetch_agents_cache()
                    self.update_status_bar()
                    log.add_message(f"Active Agent: {self.agent_id}")
                else:
                    detail = r.text
                    try:
                        detail = r.json().get("detail", r.text)
                    except Exception:
                        pass
                    log.add_message(f"Error switching agent: {detail}")
        except Exception as e:
            log.add_message(f"Error: Failed to connect to server: {e}")

    def _on_configure_finished(self, result: None) -> None:
        # Re-sync default values in TerminalScreen from env/persisted settings
        from tui.config import get_saved_model, get_saved_key, get_saved_agent
        self.temp_model = get_saved_model() or "gemini"
        self.temp_key = get_saved_key(self.temp_model)
        self.temp_agent_id = get_saved_agent()
        self._fetch_agents_cache()
        
        if not self.session_id:
            log = self.query_one(ActivityLog)
            log.add_message("Configuration updated.")

    def action_quit(self) -> None:
        self.app.exit()
