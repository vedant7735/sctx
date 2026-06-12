# tui/screens/session_load.py

import httpx
from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Static, Input, Button, ListView, ListItem
from textual.containers import Vertical, Horizontal
from textual import on

from tui.config import get_saved_key


class SessionListItem(ListItem):
    """
    ListItem for representing a session.
    """

    def __init__(self, session_data: dict):
        super().__init__()
        self.session_data = session_data

    def compose(self) -> ComposeResult:
        name = self.session_data.get("session_name") or f"Session {self.session_data['session_id']}"
        status = self.session_data.get("status", "unknown").capitalize()
        model = self.session_data.get("model") or ""
        agent = self.session_data.get("agent_id") or ""
        scope = self.session_data.get("credential_scope") or "session"
        details = f"Agent: {agent} ({model}) | Scope: {scope}"

        with Horizontal(classes="session-item-row"):
            with Vertical(classes="session-item-details"):
                yield Static(name, classes="session-item-name")
                yield Static(details, classes="session-item-meta")
            yield Static(status, classes=f"session-item-status status-{status.lower()}")


class SessionLoadScreen(Screen):
    """
    Screen to select and load an existing archived/ended session.
    """

    def __init__(self):
        super().__init__()
        self.sessions = []
        self.selected_session = None

    def compose(self) -> ComposeResult:
        with Vertical(id="session-load-container"):
            yield Static("Resume Session", id="session-load-title")
            
            # Scrollable session list
            yield ListView(id="session-list")
            
            # API Key Prompt (shown when key is needed)
            with Vertical(id="api-key-prompt-container"):
                yield Static("This session was paused and requires an API key to resume.", id="prompt-label")
                yield Input(
                    placeholder="Enter API key...",
                    password=True,
                    id="load-api-key-input"
                )
 
            # Status Message
            yield Static("", id="load-status-message")
 
            # Actions
            with Horizontal(classes="form-actions"):
                yield Button("Resume Session", variant="primary", id="btn-submit-resume")
                yield Button("End Session", id="btn-end-session")
                yield Button("Cancel", id="btn-cancel-load")
 
    def on_mount(self) -> None:
        self.query_one("#api-key-prompt-container").display = False
        self.query_one("#load-status-message").update("Fetching sessions...")
        self.run_worker(self.fetch_sessions())
 
    async def fetch_sessions(self) -> None:
        status_msg = self.query_one("#load-status-message", Static)
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get("http://127.0.0.1:8000/session/list?status=paused", timeout=5.0)
                if r.status_code == 200:
                    self.sessions = r.json()
                    status_msg.update("")
                    self.populate_list()
                else:
                    status_msg.update(f"Error: Failed to fetch sessions (HTTP {r.status_code})")
        except Exception as e:
            status_msg.update(f"Error: Failed to connect to server: {e}")
 
    def populate_list(self) -> None:
        session_list = self.query_one("#session-list", ListView)
        session_list.clear()
 
        if not self.sessions:
            self.query_one("#load-status-message", Static).update("No resumable sessions found.")
            return
 
        for sess in self.sessions:
            session_list.append(SessionListItem(sess))
 
        # Focus list
        session_list.focus()
 
    @on(ListView.Selected, "#session-list")
    def on_session_selected(self, event: ListView.Selected) -> None:
        if event.item:
            self.selected_session = event.item.session_data
            model = self.selected_session.get("model")
            scope = self.selected_session.get("credential_scope")
            
            saved_key = get_saved_key(model)
            prompt_container = self.query_one("#api-key-prompt-container")
            
            if not saved_key and scope == "session":
                # Let's show the key prompt
                prompt_container.display = True
                self.query_one("#load-api-key-input").focus()
            else:
                prompt_container.display = False
 
    @on(Button.Pressed, "#btn-cancel-load")
    def on_cancel(self) -> None:
        self.dismiss(None)
 
    @on(Input.Submitted, "#load-api-key-input")
    def on_api_key_submitted(self) -> None:
        self.query_one("#btn-submit-resume").press()
 
    @on(Button.Pressed, "#btn-submit-resume")
    async def on_submit_resume(self) -> None:
        status_msg = self.query_one("#load-status-message", Static)
        session_list = self.query_one("#session-list", ListView)
 
        if not self.selected_session:
            if session_list.index is not None and 0 <= session_list.index < len(self.sessions):
                self.selected_session = self.sessions[session_list.index]
            
        if not self.selected_session:
            status_msg.update("Error: Please select a session from the list.")
            return
 
        session_id = self.selected_session["session_id"]
        api_key = None
 
        prompt_container = self.query_one("#api-key-prompt-container")
        if prompt_container.display:
            api_key = self.query_one("#load-api-key-input", Input).value.strip()
            if not api_key:
                status_msg.update("Error: API Key is required for this session.")
                return
 
        status_msg.update("Resuming session...")
 
        try:
            payload = {"session_id": session_id}
            if api_key:
                payload["api_key"] = api_key
 
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    "http://127.0.0.1:8000/session/resume",
                    json=payload,
                    timeout=10.0
                )
                if r.status_code == 200:
                    data = r.json()
                    self.dismiss(data)
                elif r.status_code == 400 and "API key is required" in r.text:
                    prompt_container.display = True
                    self.query_one("#load-api-key-input").focus()
                    status_msg.update("Error: API key is required to resume this session.")
                else:
                    detail = r.text
                    try:
                        detail = r.json().get("detail", r.text)
                    except Exception:
                        pass
                    status_msg.update(f"Error: {detail}")
        except Exception as e:
            status_msg.update(f"Error: Failed to connect to server: {e}")

    @on(Button.Pressed, "#btn-end-session")
    async def on_submit_end(self) -> None:
        status_msg = self.query_one("#load-status-message", Static)
        session_list = self.query_one("#session-list", ListView)

        if not self.selected_session:
            if session_list.index is not None and 0 <= session_list.index < len(self.sessions):
                self.selected_session = self.sessions[session_list.index]
            
        if not self.selected_session:
            status_msg.update("Error: Please select a session from the list.")
            return

        session_id = self.selected_session["session_id"]
        status_msg.update("Ending session permanently...")

        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    "http://127.0.0.1:8000/session/end",
                    json={"session_id": session_id},
                    timeout=10.0
                )
                if r.status_code == 200:
                    status_msg.update("Session permanently ended.")
                    self.selected_session = None
                    self.run_worker(self.fetch_sessions())
                else:
                    detail = r.text
                    try:
                        detail = r.json().get("detail", r.text)
                    except Exception:
                        pass
                    status_msg.update(f"Error ending session: {detail}")
        except Exception as e:
            status_msg.update(f"Error: Failed to connect to server: {e}")
