import httpx
from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Static, Input, Select, Button
from textual.containers import Vertical, Horizontal
from textual import on

from tui.config import PROVIDER_MODELS



class AgentCreateScreen(Screen):
    """
    Screen dialog to create a new session-scoped runtime agent.
    """

    def __init__(self, is_session_start: bool = False):
        super().__init__()
        self.is_session_start = is_session_start

    def compose(self) -> ComposeResult:
        with Vertical(id="agent-create-container"):
            yield Static("Create Runtime Agent", id="agent-create-title")
            
            # Agent ID
            yield Static("Agent ID", classes="form-label")
            yield Input(
                placeholder="e.g. architect, coder, reviewer",
                id="agent-id-input"
            )

            # Provider
            yield Static("Model Provider", classes="form-label")
            provider_options = [
                ("Gemini", "gemini"),
                ("Claude", "claude"),
                ("OpenAI", "openai"),
                ("Kimi", "kimi")
            ]
            yield Select(
                options=provider_options,
                value="gemini",
                id="provider-select",
                allow_blank=False
            )

            # Model
            yield Static("Model Name", classes="form-label")
            gemini_models = PROVIDER_MODELS.get("gemini", [])
            yield Select(
                options=gemini_models,
                value="gemini-3.1-flash-lite",
                id="model-select",
                allow_blank=False
            )

            # Status Message for Errors
            yield Static("", id="agent-status-message")

            # Actions
            with Horizontal(classes="form-actions"):
                yield Button("Create Agent", variant="primary", id="btn-create")
                yield Button("Cancel", id="btn-cancel")

    def on_mount(self) -> None:
        self.update_model_select("gemini")
        self.query_one("#agent-id-input").focus()

    def update_model_select(self, provider: str) -> None:
        """Statically populate the model Select widget based on provider."""
        models = PROVIDER_MODELS.get(provider.lower(), [])
        
        select = self.query_one("#model-select", Select)
        select.set_options(models)
        if models:
            select.value = models[0][1]
        else:
            select.set_options([])
            select.value = None

    @on(Select.Changed, "#provider-select")
    def on_provider_changed(self, event: Select.Changed) -> None:
        provider = event.value
        if provider and isinstance(provider, str):
            self.update_model_select(provider)

    @on(Button.Pressed, "#btn-cancel")
    def on_cancel(self) -> None:
        self.dismiss(None)

    @on(Input.Submitted, "#agent-id-input")
    def on_agent_id_submitted(self) -> None:
        self.query_one("#btn-create").press()

    @on(Button.Pressed, "#btn-create")
    async def on_create(self) -> None:
        agent_id = self.query_one("#agent-id-input", Input).value.strip()
        provider = self.query_one("#provider-select", Select).value
        model = self.query_one("#model-select", Select).value
        status_msg = self.query_one("#agent-status-message", Static)

        if not agent_id:
            status_msg.update("Error: Agent ID is required.")
            return
        if not provider:
            status_msg.update("Error: Provider selection is required.")
            return
        if not model:
            status_msg.update("Error: Model selection is required.")
            return

        if self.is_session_start:
            self.dismiss({
                "agent_id": agent_id,
                "provider": provider,
                "model": model
            })
            return

        status_msg.update("Creating agent and switching...")

        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    "http://127.0.0.1:8000/session/agent",
                    json={
                        "agent_id": agent_id,
                        "provider": provider,
                        "model": model
                    },
                    timeout=10.0
                )
                if r.status_code == 200:
                    data = r.json()
                    self.dismiss(data)
                else:
                    detail = r.text
                    try:
                        detail = r.json().get("detail", r.text)
                    except Exception:
                        pass
                    status_msg.update(f"Error: {detail}")
        except Exception as e:
            status_msg.update(f"Error: Failed to connect to server: {e}")
