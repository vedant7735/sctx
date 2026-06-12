# tui/app.py

from textual.app import App, ComposeResult
from textual.widgets import Header, Footer
from textual import on
from textual.widgets import Input

from tui.screens.workspace import TerminalScreen
from tui.config import get_saved_key, SUPPORTED_MODELS


class SctxApp(App):
    """
    Root application.

    Manages screen transitions and shared session state.
    """

    CSS_PATH = "styles.css"

    def __init__(self):
        super().__init__()

        self.session_id: str | None = None
        self.agent_id: str | None = None
        self.model: str | None = None

    def on_mount(self) -> None:
        """
        On launch, push TerminalScreen directly.
        """
        self.push_screen(TerminalScreen())

    @on(Input.Submitted)
    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.value.strip().lower() == "/back":
            event.stop()
            event.input.value = ""
            if self.screen.__class__.__name__ != "TerminalScreen":
                self.pop_screen()


def run():
    app = SctxApp()
    app.run()
