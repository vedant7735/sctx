# tui/screens/configuration.py

from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Static, Input, Button, Checkbox
from textual.containers import Vertical, Horizontal
from textual import on

from tui.config import (
    get_supported_models,
    get_saved_key,
    save_key,
    get_saved_model,
    save_model
)


class ConfigurationScreen(Screen):
    """
    Configuration screen with a split-pane layout to manage providers and API keys.
    """

    BINDINGS = [
        ("escape", "back", "Back to Terminal"),
    ]

    def __init__(self):
        super().__init__()
        self.providers = get_supported_models()
        self.selected_provider = None

    def compose(self) -> ComposeResult:
        with Horizontal(id="config-split-layout"):
            # Left Sidebar
            with Vertical(id="config-sidebar"):
                yield Button("← Back to Terminal", id="btn-back")
                
                yield Static("Configure Providers", id="sidebar-header")
                with Vertical(id="providers-list-container"):
                    for provider in self.providers:
                        yield Button(f"• {provider.upper()}", id=f"btn-prov-{provider}", classes="btn-agent-select")

            # Right Editor Panel
            with Vertical(id="config-editor"):
                # Initial Splash/Info shown before selection
                with Vertical(id="editor-splash"):
                    yield Static("Select a provider from the sidebar to configure its API settings.", id="splash-editor-text")
                
                # Actual form (hidden by default)
                with Vertical(id="editor-form"):
                    yield Static("Provider Settings", id="editor-title")
                    
                    yield Static("Provider / Model", classes="form-label")
                    yield Static("", id="edit-provider-name")
                    
                    yield Static("API Key", classes="form-label")
                    yield Input(placeholder="Enter API key...", password=True, id="edit-api-key")
                    yield Static("", id="edit-api-key-status")
                    
                    yield Checkbox("Mark as Default Model", id="edit-default-checkbox")
                    
                    yield Static("", id="editor-status-message")
                    
                    with Horizontal(classes="form-actions"):
                        yield Button("Save Settings", variant="primary", id="btn-save-provider")

    def on_mount(self) -> None:
        self.query_one("#editor-form").display = False
        self.query_one("#editor-splash").display = True
        self.rebuild_sidebar()

    def rebuild_sidebar(self) -> None:
        """Update provider labels and selection styling."""
        default_model = get_saved_model()
        for provider in self.providers:
            try:
                btn = self.query_one(f"#btn-prov-{provider}", Button)
                is_default = (provider == default_model)
                has_key = bool(get_saved_key(provider))
                
                # Format label based on state
                if is_default and has_key:
                    btn.label = f"• {provider.upper()} (Default & Saved)"
                elif is_default:
                    btn.label = f"• {provider.upper()} (Default)"
                elif has_key:
                    btn.label = f"• {provider.upper()} (Saved)"
                else:
                    btn.label = f"• {provider.upper()} (No Key)"

                # Toggle selection styling class
                if self.selected_provider == provider:
                    btn.add_class("btn-selected")
                else:
                    btn.remove_class("btn-selected")
            except Exception:
                pass

    def load_provider_to_editor(self, provider: str) -> None:
        """Load provider configurations into the editor form."""
        self.selected_provider = provider

        # Show form, hide splash
        self.query_one("#editor-splash").display = False
        self.query_one("#editor-form").display = True

        # Prefill fields
        self.query_one("#edit-provider-name", Static).update(provider.upper())
        
        saved_key = get_saved_key(provider) or ""
        self.query_one("#edit-api-key", Input).value = saved_key
        
        key_status = "Key status: Configured (Saved in .env)" if saved_key else "Key status: Not configured (No key found)"
        self.query_one("#edit-api-key-status", Static).update(key_status)
        
        is_default = (provider == get_saved_model())
        self.query_one("#edit-default-checkbox", Checkbox).value = is_default

        self.query_one("#editor-status-message", Static).update("")
        self.query_one("#edit-api-key").focus()
        self.rebuild_sidebar()

    @on(Button.Pressed)
    async def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if not button_id:
            return

        if button_id == "btn-back":
            self.action_back()
        elif button_id.startswith("btn-prov-"):
            provider = button_id[len("btn-prov-"):]
            self.load_provider_to_editor(provider)
        elif button_id == "btn-save-provider":
            self.save_provider_details()

    def save_provider_details(self) -> None:
        """Save edited provider details to .env."""
        if not self.selected_provider:
            return

        api_key = self.query_one("#edit-api-key", Input).value.strip()
        is_default = self.query_one("#edit-default-checkbox", Checkbox).value
        status_msg = self.query_one("#editor-status-message", Static)

        status_msg.update("Saving configurations...")

        try:
            # Save API key to .env
            save_key(self.selected_provider, api_key)

            # If default is checked, update default model in .env
            if is_default:
                save_model(self.selected_provider)
            else:
                # If unchecked and was default, clear it
                if get_saved_model() == self.selected_provider:
                    save_model("")

            status_msg.update("Configurations saved successfully.")
            self.rebuild_sidebar()
            self.load_provider_to_editor(self.selected_provider)

        except Exception as e:
            status_msg.update(f"Error: Failed to save configurations: {e}")

    def action_back(self) -> None:
        self.dismiss(None)
