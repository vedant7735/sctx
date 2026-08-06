# tui/screens/session_branch.py

from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Static, Input, Button
from textual.containers import Vertical, Horizontal
from textual import on


class SessionBranchConfirmation(ModalScreen):
    """
    Modal dialog to confirm branching from a parent session.
    Presents an input field for the branch name (prefilled).
    """

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
        ("ctrl+d", "submit", "Branch"),
    ]

    def __init__(self, parent_id: str, parent_name: str):
        super().__init__()
        self.parent_id = parent_id
        self.parent_name = parent_name

    def compose(self) -> ComposeResult:
        default_branch_name = f"Branch of {self.parent_name}" if self.parent_name else f"Branch of {self.parent_id}"
        yield Vertical(
            Static(
                f"  Branch Session · {self.parent_name or self.parent_id}",
                id="branch-dialog-title"
            ),
            Static(
                "  ─" * 24,
                id="branch-dialog-separator"
            ),
            Static(
                "  New Branch Name:",
                classes="dialog-label"
            ),
            Input(
                value=default_branch_name,
                placeholder="e.g. Refactor Branch",
                id="branch-name-input",
                classes="dialog-input"
            ),
            Horizontal(
                Button("Branch", id="btn-dialog-submit"),
                Button("Cancel", id="btn-dialog-cancel"),
                classes="setup-form-actions"
            ),
            id="branch-dialog"
        )

    def on_mount(self) -> None:
        """Focus the branch name input field on open."""
        self.query_one("#branch-name-input", Input).focus()

    def action_submit(self) -> None:
        """Collect fields and return to workspace."""
        branch_name = self.query_one(
            "#branch-name-input",
            Input
        ).value.strip()

        if not branch_name:
            # Don't submit empty branch name
            return

        self.dismiss(branch_name)

    def action_cancel(self) -> None:
        """Close without submitting."""
        self.dismiss(None)

    @on(Button.Pressed)
    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button clicks."""
        if event.button.id == "btn-dialog-submit":
            self.action_submit()
        elif event.button.id == "btn-dialog-cancel":
            self.action_cancel()

    @on(Input.Submitted, "#branch-name-input")
    def on_input_submitted(self) -> None:
        """Handle Enter key on the input field."""
        self.action_submit()
