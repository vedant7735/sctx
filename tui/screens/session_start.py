# tui/screens/session_start.py

import httpx
from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Static, Input, Select, RadioSet, RadioButton, Button
from textual.containers import VerticalScroll, Vertical, Horizontal
from textual import on

from tui.config import get_supported_models, get_saved_key


class StartAgentRow(Horizontal):
    """
    Minimalist horizontal row representing an agent in the roster.
    """

    def __init__(self, agent_data: dict, is_first: bool, remove_callback):
        super().__init__(classes="start-agent-row")
        self.agent_data = agent_data
        self.is_first = is_first
        self.remove_callback = remove_callback

    def compose(self) -> ComposeResult:
        agent_id = self.agent_data["agent_id"]
        provider = self.agent_data["provider"]
        model = self.agent_data["model"]

        label = f"{agent_id} ({provider}: {model})"
        if self.is_first:
            label += " (active)"

        yield Static(label, classes="start-agent-label")
        if not self.is_first:
            yield Button("Remove", classes="btn-remove-agent")

    @on(Button.Pressed, ".btn-remove-agent")
    def on_remove(self) -> None:
        self.remove_callback(self.agent_data)


class SessionStartScreen(Screen):
    """
    Screen to start a new named session.
    """

    def __init__(self, prefilled_name: str = ""):
        super().__init__()
        self.prefilled_name = prefilled_name
        self.supported_models = get_supported_models()
        default_model = self.supported_models[0] if self.supported_models else "gemini"
        
        # Initially populate with one default agent matching the default selected model/provider
        self.agents = [{
            "agent_id": f"{default_model}_001",
            "provider": default_model,
            "model": self.get_default_model_name(default_model)
        }]

    def get_default_model_name(self, provider: str) -> str:
        model_map = {
            "gemini": "gemini-2.5-pro",
            "claude": "claude-3-5-sonnet-latest",
            "openai": "gpt-4o",
            "kimi": "moonshot-v1-8k"
        }
        return model_map.get(provider.lower(), "gemini-2.5-pro")

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="session-start-container"):
            yield Static("Start New Session", id="session-start-title")
            
            with Horizontal(id="session-start-columns"):
                # Left Column: Session parameters
                with Vertical(id="left-column"):
                    yield Static("Session Name", classes="form-label")
                    yield Input(
                        value=self.prefilled_name,
                        placeholder="e.g. Context Retrieval Refactor",
                        id="session-name-input"
                    )

                    yield Static("Model Provider", classes="form-label")
                    model_options = [(m, m) for m in self.supported_models]
                    default_model = self.supported_models[0] if self.supported_models else "gemini"
                    yield Select(
                        options=model_options,
                        value=default_model,
                        id="model-select",
                        allow_blank=False
                    )

                    with Vertical(id="credentials-container"):
                        yield Static("API Key Credentials", classes="form-label")
                        yield RadioSet(
                            RadioButton("Use Persistent Key (detected)", id="radio-persistent", value=True),
                            RadioButton("Provide Session-scoped Key", id="radio-session"),
                            id="credential-radio-set"
                        )
                        yield Input(
                            placeholder="Enter session-scoped API key...",
                            password=True,
                            id="api-key-input"
                        )

                # Right Column: Agents roster
                with Vertical(id="right-column"):
                    yield Static("Agents", classes="form-label")
                    with Vertical(id="start-agents-container"):
                        with Vertical(id="start-agents-list"):
                            pass
                        yield Button("+ Add Agent", id="btn-add-agent")

            # Status Message for Errors
            yield Static("", id="start-status-message")

            # Actions
            with Horizontal(classes="form-actions"):
                yield Button("Start Session", variant="primary", id="btn-start")
                yield Button("Cancel", id="btn-cancel")

    def on_mount(self) -> None:
        self.update_credential_ui()
        self.populate_agents_list()
        self.query_one("#session-name-input").focus()

    def populate_agents_list(self) -> None:
        agents_list = self.query_one("#start-agents-list", Vertical)
        for child in list(agents_list.children):
            child.remove()
        
        for idx, agent in enumerate(self.agents):
            agents_list.mount(StartAgentRow(agent, is_first=(idx == 0), remove_callback=self.remove_agent))

    def remove_agent(self, agent: dict) -> None:
        if agent in self.agents:
            self.agents.remove(agent)
            self.populate_agents_list()

    def update_credential_ui(self) -> None:
        """Update the credentials UI state based on selected model and saved keys."""
        try:
            model_select = self.query_one("#model-select", Select)
            selected_model = model_select.value
        except Exception:
            return

        if not selected_model or not isinstance(selected_model, str):
            try:
                self.query_one("#credential-radio-set", RadioSet).display = False
                self.query_one("#api-key-input", Input).display = True
            except Exception:
                pass
            return

        saved_key = get_saved_key(selected_model)
        radio_set = self.query_one("#credential-radio-set", RadioSet)
        api_key_input = self.query_one("#api-key-input", Input)

        if saved_key:
            radio_set.display = True
            if radio_set.pressed_index == 0:
                api_key_input.display = False
            else:
                api_key_input.display = True
        else:
            radio_set.display = False
            api_key_input.display = True

    @on(Select.Changed, "#model-select")
    def on_model_changed(self, event: Select.Changed) -> None:
        provider = event.value
        if provider and self.agents:
            # Update the first (active) agent in the roster to match the selected provider
            self.agents[0] = {
                "agent_id": f"{provider}_001",
                "provider": provider,
                "model": self.get_default_model_name(provider)
            }
            self.populate_agents_list()
            self.update_credential_ui()

    @on(RadioSet.Changed, "#credential-radio-set")
    def on_credential_choice_changed(self, event: RadioSet.Changed) -> None:
        self.update_credential_ui()

    @on(Button.Pressed, "#btn-cancel")
    def on_cancel(self) -> None:
        self.dismiss(None)

    @on(Input.Submitted, "#session-name-input")
    def on_session_name_submitted(self) -> None:
        self.query_one("#btn-start").press()

    @on(Input.Submitted, "#api-key-input")
    def on_api_key_submitted(self) -> None:
        self.query_one("#btn-start").press()

    @on(Button.Pressed, "#btn-add-agent")
    def on_add_agent_pressed(self) -> None:
        from tui.screens.agent_create import AgentCreateScreen
        self.app.push_screen(AgentCreateScreen(is_session_start=True), callback=self.on_agent_added)

    def on_agent_added(self, new_agent: dict | None) -> None:
        if new_agent:
            if any(a["agent_id"] == new_agent["agent_id"] for a in self.agents):
                self.query_one("#start-status-message", Static).update(
                    f"Error: Agent ID '{new_agent['agent_id']}' already exists in roster."
                )
                return
            self.agents.append(new_agent)
            self.populate_agents_list()
            self.query_one("#start-status-message", Static).update("")

    @on(Button.Pressed, "#btn-start")
    async def on_start(self) -> None:
        session_name = self.query_one("#session-name-input", Input).value.strip()
        model = self.query_one("#model-select", Select).value
        status_msg = self.query_one("#start-status-message", Static)

        if not session_name:
            status_msg.update("Error: Session Name is required.")
            return
            
        if not self.agents:
            status_msg.update("Error: At least one agent is required.")
            return

        # Determine credentials
        saved_key = get_saved_key(model)
        radio_set = self.query_one("#credential-radio-set", RadioSet)
        api_key_input = self.query_one("#api-key-input", Input)

        api_key = None
        scope = "session"

        if saved_key and radio_set.pressed_index == 0:
            api_key = saved_key
            scope = "persistent"
        else:
            api_key = api_key_input.value.strip()
            scope = "session"

        if not api_key:
            status_msg.update("Error: API Key is required.")
            return

        status_msg.update("Starting session...")

        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    "http://127.0.0.1:8000/session/start",
                    json={
                        "model": model,
                        "api_key": api_key,
                        "session_name": session_name,
                        "credential_scope": scope,
                        "save_to_env": False,
                        "agents": self.agents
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
