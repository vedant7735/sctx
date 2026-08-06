# tui/screens/save_artifact.py

from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Static, Input, Button
from textual.containers import Vertical, Horizontal
from textual import on


class SaveArtifactDialog(ModalScreen):
    """
    Modal dialog to prompt for saving an artifact locally.
    Presents an input field for the local destination path (prefilled).
    """

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
        ("ctrl+s", "submit", "Save"),
    ]

    def __init__(self, default_path: str):
        super().__init__()
        self.default_path = default_path

    def compose(self) -> ComposeResult:
        yield Vertical(
            Static("  Save Artifact Locally", id="save-dialog-title"),
            Static("  ─" * 24, id="save-dialog-separator"),
            Static("  Destination File Path:", classes="dialog-label"),
            Input(
                value=self.default_path,
                placeholder="e.g. ./ADR.md",
                id="save-path-input",
                classes="dialog-input"
            ),
            Horizontal(
                Button("Save", id="btn-save-submit"),
                Button("Cancel", id="btn-save-cancel"),
                classes="setup-form-actions"
            ),
            id="save-dialog"
        )

    def on_mount(self) -> None:
        """Focus the path input on open."""
        self.query_one("#save-path-input", Input).focus()

    def action_submit(self) -> None:
        """Collect input and return path."""
        path = self.query_one("#save-path-input", Input).value.strip()
        if not path:
            return
        self.dismiss(path)

    def action_cancel(self) -> None:
        """Close modal without saving."""
        self.dismiss(None)

    @on(Button.Pressed)
    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button clicks."""
        if event.button.id == "btn-save-submit":
            self.action_submit()
        elif event.button.id == "btn-save-cancel":
            self.action_cancel()

    @on(Input.Submitted, "#save-path-input")
    def on_input_submitted(self) -> None:
        """Handle Enter key on path input."""
        self.action_submit()
