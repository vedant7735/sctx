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

    def compose(self) -> ComposeResult:
        with Vertical(id="workspace-container"):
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
        """Capture global keystrokes for suggestion list navigation."""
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
        elif cmd.verb == "context":
            self._cmd_context(cmd)
        elif cmd.verb == "analytics":
            self._cmd_analytics(cmd)
        elif cmd.verb == "model":
            self._cmd_model(cmd)
        elif cmd.verb in ("key", "api_key"):
            self._cmd_key(cmd)
        elif cmd.verb == "back":
            self._cmd_back(cmd)
        elif cmd.verb == "help":
            self._cmd_help(cmd)
        elif cmd.verb == "configure":
            self._cmd_configure(cmd)
        elif cmd.verb == "unknown":
            self.query_one(ActivityLog).add_message(
                f"Unknown command: '{cmd.raw}'. Type 'help' for command reference."
            )
        elif cmd.verb == "":
            pass

    def _cmd_freeform(self, cmd: ParsedCommand) -> None:
        """Handle free-form task assignment."""
        if not self.session_id:
            self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
            return

        desc = cmd.raw.strip()
        # Submit to the active agent or default agent
        agent_id = self.agent_id or f"{self.model}_001" if self.model else "gemini_001"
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
                    timeout=10.0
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
                "Usage: session start\n       session pause\n       session resume\n       session list\n       session current\n       session end"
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
        self.session_agents = session_data.get("agents", [])
        self._fetch_agents_cache()
        
        log = self.query_one(ActivityLog)
        log.clear()
        log.add_message(f"Session started: {self.session_id}")
        log.add_message(f"  Name:  {session_data.get('session_name')}")
        log.add_message(f"  Agent: {self.agent_id}")
        log.add_message(f"  Model: {self.model}")

    def _on_session_resumed(self, session_data: dict | None) -> None:
        if not session_data:
            return
        self.session_id = session_data["session_id"]
        self.agent_id = session_data["agent_id"]
        self.model = session_data["model"]
        self.session_agents = session_data.get("agents", [])
        self._fetch_agents_cache()
        
        log = self.query_one(ActivityLog)
        log.clear()
        log.add_message(f"Session resumed and reactivated: {self.session_id}")
        log.add_message(f"  Name:  {session_data.get('session_name')}")
        log.add_message(f"  Agent: {self.agent_id}")
        log.add_message(f"  Model: {self.model}")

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
                    self.session_agents = []
                    self._fetch_agents_cache()
                    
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
        """Fetch and display all SCTX sessions and their statuses."""
        log = self.query_one(ActivityLog)
        log.add_message("Fetching all sessions...")
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get("http://127.0.0.1:8000/session/list", timeout=10.0)
                if r.status_code == 200:
                    sessions = r.json()
                    if not sessions:
                        log.add_message("No historical sessions found.")
                        return
                    
                    log.add_message("")
                    log.add_message("Session Name                 Status")
                    log.add_message("------------------------------------")
                    for s in sessions:
                        name = s.get("session_name") or f"Session {s.get('session_id')}"
                        status = s.get("status", "unknown")
                        log.add_message(f"{name:<28} {status}")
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
                    self.session_agents = []
                    self._fetch_agents_cache()
                    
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
    async def _cmd_context(self, cmd: ParsedCommand) -> None:
        """Handle context query command."""
        if not self.session_id:
            self.query_one(ActivityLog).add_message("Error: No active session. Please start a session first.")
            return

        if not cmd.args:
            self.query_one(ActivityLog).add_message("Usage: context <file_path>")
            return

        file_path = cmd.args[0]
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get(f"http://127.0.0.1:8000/context/{file_path}", timeout=5.0)
                if r.status_code == 200:
                    contexts = r.json()
                    if not contexts:
                        self.query_one(ActivityLog).add_message(f"No existing context found for {file_path}")
                    else:
                        self.query_one(ActivityLog).add_message(f"Context for {file_path}:")
                        for ctx in contexts:
                            timestamp = ctx.get("timestamp", "")
                            self.query_one(ActivityLog).add_message(
                                f"  [{timestamp}] {ctx.get('agent_id')}: Registered {ctx.get('event_type')}: {ctx.get('content')}"
                            )
                else:
                    self.query_one(ActivityLog).add_message(f"Error fetching context: HTTP {r.status_code}")
        except Exception as e:
            self.query_one(ActivityLog).add_message(f"Failed to connect to server: {e}")

    def _cmd_analytics(self, cmd: ParsedCommand) -> None:
        """Handle analytics display command."""
        if not self.session_id:
            self.query_one(ActivityLog).add_message("Error: No active session.")
            return

        analytics_dir = Path("sessions") / self.session_id / "analytics"
        if not analytics_dir.exists():
            self.query_one(ActivityLog).add_message("No task analytics available yet.")
            return

        filepath = None
        if getattr(self, "current_task_id", None):
            cand = analytics_dir / f"task_{self.current_task_id}.txt"
            if cand.exists():
                filepath = cand

        if not filepath:
            # Fallback to the latest task file
            files = list(analytics_dir.glob("task_*.txt"))
            if not files:
                self.query_one(ActivityLog).add_message("No task analytics available yet.")
                return
            # Sort by modification time
            files.sort(key=lambda x: x.stat().st_mtime, reverse=True)
            filepath = files[0]

        try:
            content = filepath.read_text(encoding="utf-8")
        except Exception as e:
            self.query_one(ActivityLog).add_message(f"Error reading analytics: {e}")
            return

        # Parse the file content
        lines = content.splitlines()
        task_desc = "Unknown Task"
        agent_id = "unknown_agent"
        requests = []
        
        current_req = {}
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if line.startswith("Task:"):
                task_desc = line[5:].strip()
            elif line.startswith("Agent:"):
                agent_id = line[6:].strip()
            elif line.startswith("[Request #"):
                if current_req:
                    requests.append(current_req)
                # Extract request number
                current_req = {"num": line[10:-1]}
            elif line.startswith("Type:"):
                current_req["type"] = line[5:].strip()
            elif line.startswith("Target:"):
                current_req["target"] = line[7:].strip()
            elif line.startswith("Input Tokens:"):
                val = line[13:].strip()
                current_req["input"] = val
            elif line.startswith("Output Tokens:"):
                val = line[14:].strip()
                current_req["output"] = val
            elif line.startswith("Total Tokens:"):
                val = line[13:].strip()
                current_req["total"] = val

        if current_req:
            requests.append(current_req)

        if not requests:
            self.query_one(ActivityLog).add_message("No task analytics records found in file.")
            return

        # Calculate totals
        total_requests = len(requests)
        total_input = 0
        total_output = 0
        total_tokens = 0
        
        # Consumers dictionary: display name -> total tokens
        consumers = {}
        # Duplicate tracking: (type, target) -> count
        operation_counts = {}

        for req in requests:
            inp = req.get("input", "0")
            out = req.get("output", "0")
            tot = req.get("total", "0")
            
            try:
                inp_val = int(inp) if inp != "N/A" else 0
                out_val = int(out) if out != "N/A" else 0
                tot_val = int(tot) if tot != "N/A" else 0
            except ValueError:
                inp_val, out_val, tot_val = 0, 0, 0
                
            total_input += inp_val
            total_output += out_val
            total_tokens += tot_val

            op_type = req.get("type", "Reasoning")
            target = req.get("target", "Model Reasoning")

            # Determine consumer display name
            if op_type == "Context Retrieval":
                display_name = f"{target} Retrieval"
            elif op_type == "File Read":
                display_name = f"{target} Read"
            elif op_type == "File Write":
                display_name = f"{target} Write"
            elif op_type == "Memory Save":
                display_name = f"{target} Save"
            else:
                display_name = target

            consumers[display_name] = consumers.get(display_name, 0) + tot_val

            # Track duplicate operations
            key = (op_type, target)
            operation_counts[key] = operation_counts.get(key, 0) + 1

        # Format output
        output_lines = []
        output_lines.append(f"/analytics\n")
        output_lines.append(f"Task: {task_desc}")
        output_lines.append(f"Agent: {agent_id}")
        output_lines.append(f"Requests: {total_requests}\n")

        for req in requests:
            r_num = req.get("num", "?")
            op_type = req.get("type", "Reasoning")
            target = req.get("target", "Model Reasoning")
            inp = req.get("input", "0")
            out = req.get("output", "0")
            tot = req.get("total", "0")
            
            output_lines.append(f"#{r_num} {op_type}")
            output_lines.append(f"Target: {target}")
            output_lines.append(f"Input: {inp}")
            output_lines.append(f"Output: {out}")
            output_lines.append(f"Total: {tot}\n")

        output_lines.append("--------------------------------")
        output_lines.append(f"Total Requests: {total_requests}")
        output_lines.append(f"Input Tokens: {total_input}")
        output_lines.append(f"Output Tokens: {total_output}")
        output_lines.append(f"Total Tokens: {total_tokens}")
        output_lines.append("--------------------------------\n")

        # Top Consumers
        sorted_consumers = sorted(consumers.items(), key=lambda x: x[1], reverse=True)
        output_lines.append("Top Consumers:")
        for idx, (name, val) in enumerate(sorted_consumers):
            output_lines.append(f"{idx+1}. {name}")

        # Duplicate Operations
        duplicates = []
        for (op_type, target), count in operation_counts.items():
            if count > 1:
                if op_type == "Context Retrieval":
                    duplicates.append(f"- {target} retrieved {count} times")
                elif op_type == "File Read":
                    duplicates.append(f"- {target} read {count} times")
                elif op_type == "File Write":
                    duplicates.append(f"- {target} written {count} times")
                elif op_type == "Memory Save":
                    duplicates.append(f"- {target} saved {count} times")
                else:
                    duplicates.append(f"- {target} reasoning run {count} times")

        if duplicates:
            output_lines.append("\nDuplicate Operations:")
            output_lines.extend(duplicates)

        self.query_one(ActivityLog).add_message("\n".join(output_lines))

    @work
    async def _cmd_model(self, cmd: ParsedCommand) -> None:
        """Handle model list and configuration."""
        from tui.config import SUPPORTED_MODELS
        if not cmd.args:
            if self.session_id:
                self.query_one(ActivityLog).add_message(f"Current active session model: {self.model}")
            else:
                self.query_one(ActivityLog).add_message(f"Configured temporary model: {self.temp_model}")
            return

        sub = cmd.args[0].lower()
        if sub == "list":
            self.query_one(ActivityLog).add_message("Supported Models:")
            for m in SUPPORTED_MODELS:
                self.query_one(ActivityLog).add_message(f"  - {m}")
        elif sub == "set":
            if len(cmd.args) < 2:
                self.query_one(ActivityLog).add_message("Usage: model set <model_name>")
                return
            model_name = cmd.args[1].lower()
            if model_name not in SUPPORTED_MODELS:
                available = ", ".join(SUPPORTED_MODELS)
                self.query_one(ActivityLog).add_message(
                    f"Error: Unsupported model '{model_name}'. Available models: {available}"
                )
                return
            
            self.temp_model = model_name
            save_model(model_name)
            self.query_one(ActivityLog).add_message(f"Model set to '{model_name}'. Checking backend environment for API key...")
            
            # Query backend to see if env API key is present
            try:
                async with httpx.AsyncClient() as client:
                    r = await client.get(f"http://127.0.0.1:8000/session/env/{model_name}", timeout=5.0)
                    if r.status_code == 200:
                        data = r.json()
                        saved_key = data.get("saved_key")
                        if saved_key:
                            self.temp_key = saved_key
                            self.query_one(ActivityLog).add_message(
                                f"API key automatically detected and set for '{model_name}'."
                            )
                            return
            except Exception:
                pass
            
            self.query_one(ActivityLog).add_message(
                f"No API key detected for '{model_name}'. Please configure it using: key set <api_key>"
            )
        else:
            self.query_one(ActivityLog).add_message(f"Unknown model sub-command: '{sub}'. Usage: model list, model set <model_name>")

    def _cmd_key(self, cmd: ParsedCommand) -> None:
        """Handle API key configuration."""
        if not cmd.args or cmd.args[0].lower() != "set":
            self.query_one(ActivityLog).add_message("Usage: key set <api_key>")
            return
        if len(cmd.args) < 2:
            self.query_one(ActivityLog).add_message("Usage: key set <api_key>")
            return
        
        self.temp_key = cmd.args[1]
        save_key(self.temp_model, self.temp_key)
        masked_key = self.temp_key[:4] + "..." + self.temp_key[-4:] if len(self.temp_key) > 8 else "********"
        self.query_one(ActivityLog).add_message(f"API key set to {masked_key} for model '{self.temp_model}' and saved to configuration.")

    def _cmd_help(self, cmd: ParsedCommand) -> None:
        """Display command reference list."""
        log = self.query_one(ActivityLog)
        log.add_message("Available Commands")
        log.add_message("")
        log.add_message("  help")
        log.add_message("  task")
        log.add_message("  agent")
        log.add_message("  model")
        log.add_message("  configure")
        log.add_message("  context")
        log.add_message("  analytics")
        log.add_message("  session")
        log.add_message("  quit")

    def _cmd_back(self, cmd: ParsedCommand) -> None:
        """Handle back command on TerminalScreen."""
        self.query_one(ActivityLog).add_message("Already at root workspace.")

    def _cmd_configure(self, cmd: ParsedCommand) -> None:
        """Handle dedicated configuration commands."""
        log = self.query_one(ActivityLog)
        
        if not cmd.args:
            self.app.push_screen(ConfigurationScreen(), callback=self._on_configure_finished)
            return

        sub = cmd.args[0].lower()
        if sub == "provider":
            if len(cmd.args) < 3 or cmd.args[1].lower() != "add":
                log.add_message("Usage: /configure provider add <name>")
                return
            name = cmd.args[2].lower()
            providers = get_supported_models()
            
            if name in providers:
                log.add_message(f"Provider '{name}' is already in the list of supported providers.")
            else:
                providers.append(name)
                save_supported_models(providers)
                log.add_message(f"Provider '{name}' added successfully.")

        elif sub == "key":
            if len(cmd.args) < 4 or cmd.args[1].lower() != "set":
                log.add_message("Usage: /configure key set <provider> <api_key>")
                return
            provider = cmd.args[2].lower()
            api_key = cmd.args[3]
            
            # Warn if provider is not in supported list
            providers = get_supported_models()
            if provider not in providers:
                log.add_message(f"Warning: Provider '{provider}' is not in supported providers list: {', '.join(providers)}")
                
            save_key(provider, api_key)
            if provider == self.temp_model:
                self.temp_key = api_key
            
            masked_key = api_key[:4] + "..." + api_key[-4:] if len(api_key) > 8 else "********"
            log.add_message(f"API key set to {masked_key} for provider '{provider}' and saved to configuration.")

        elif sub == "model":
            if len(cmd.args) < 3 or cmd.args[1].lower() != "set":
                log.add_message("Usage: /configure model set <model_name>")
                return
            model_name = cmd.args[2].lower()
            providers = get_supported_models()
            if model_name not in providers:
                log.add_message(f"Error: Provider '{model_name}' is not supported. Supported: {', '.join(providers)}")
                return
                
            self.temp_model = model_name
            save_model(model_name)
            
            # Load key if exists
            saved_key = get_saved_key(model_name)
            if saved_key:
                self.temp_key = saved_key
                log.add_message(f"Default model set to '{model_name}'. API key loaded.")
            else:
                self.temp_key = None
                log.add_message(f"Default model set to '{model_name}'. No API key configured yet.")

        else:
            log.add_message(f"Unknown sub-command: '{sub}'. Type '/configure' for usage reference.")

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
