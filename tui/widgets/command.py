# tui/widgets/command.py

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Input, Static
from textual.containers import Horizontal
from textual.message import Message


class CommandInput(Widget):
    """
    Command input at the bottom of workspace.

    Emits CommandInput.Submitted when user presses Enter.
    Shows "> " prompt prefix.
    """

    DEFAULT_CSS = """
    CommandInput {
        height: 3;
        background: #202020;
        padding: 1 4;
    }
    
    #command-container {
        layout: horizontal;
        height: 1;
    }

    #command-prompt {
        color: #7A7A7A;
        text-style: bold;
        width: 2;
        height: 1;
        content-align: left middle;
    }

    CommandInput Input {
        background: transparent !important;
        border: none !important;
        color: #D0D0D0;
        height: 1 !important;
        min-height: 0 !important;
        width: 1fr;
        padding: 0 !important;
        margin: 0 !important;
    }

    CommandInput Input:focus {
        border: none !important;
        background: transparent !important;
    }
    """

    class Submitted(Message):
        """Posted when user submits a command."""

        def __init__(self, value: str):
            super().__init__()
            self.value = value

    def compose(self) -> ComposeResult:
        yield Horizontal(
            Static("> ", id="command-prompt"),
            Input(id="command-field"),
            id="command-container"
        )

    def on_mount(self) -> None:
        """Focus command input on mount."""
        self.query_one("#command-field", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Forward submitted event with value."""
        value = event.value.strip()
        event.input.value = ""  # Clear input after submit

        if value:
            self.post_message(self.Submitted(value=value))
