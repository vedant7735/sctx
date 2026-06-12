# tui/widgets/task_dialog.py

from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Static, Input, TextArea, Button
from textual.containers import Vertical, Horizontal
from textual import on


class TaskDialog(ModalScreen):
    """
    Modal dialog for task assignment.

    Two fields:
    - Description (required)
    - Additional context (optional)

    Returns dict with agent_id, task, context on Ctrl+D.
    Returns None on Esc.
    """

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
        ("ctrl+d", "submit", "Start"),
    ]

    def __init__(self, agent_id: str):
        super().__init__()
        self.agent_id = agent_id

    def compose(self) -> ComposeResult:
        yield Vertical(
            Static(
                f"  New Task · {self.agent_id}",
                id="task-dialog-title"
            ),
            Static(
                "  ─" * 24,
                id="task-dialog-separator"
            ),
            Static(
                "  Description:",
                classes="dialog-label"
            ),
            Input(
                placeholder="What should the agent do?",
                id="task-description",
                classes="dialog-input"
            ),
            Static(
                "  ─" * 24,
            ),
            Static(
                "  Additional Context (optional):",
                classes="dialog-label"
            ),
            TextArea(
                id="task-context",
                classes="dialog-context-input"
            ),
            Horizontal(
                Button("Start", id="btn-dialog-submit"),
                Button("Cancel", id="btn-dialog-cancel"),
                classes="setup-form-actions"
            ),
            id="task-dialog"
        )

    def on_mount(self) -> None:
        """Focus description field on open."""
        self.query_one("#task-description", Input).focus()

    def action_submit(self) -> None:
        """Collect fields and return to workspace."""
        description = self.query_one(
            "#task-description",
            Input
        ).value.strip()

        if not description:
            # Don't submit empty task
            return

        context = self.query_one(
            "#task-context",
            TextArea
        ).text.strip()

        self.dismiss({
            "agent_id": self.agent_id,
            "task": description,
            "context": context,
        })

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
