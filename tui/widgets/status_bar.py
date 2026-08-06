# tui/widgets/status_bar.py

from textual.widget import Widget
from textual.reactive import reactive
from tui.config import VERSION

class StatusBar(Widget):
    """
    Persistent single-line bar showing current SCTX session details.
    """
    
    DEFAULT_CSS = """
    StatusBar {
        height: 1;
        background: #2A2A2A;
        color: #CDCDCD;
        dock: top;
        content-align: left middle;
        padding: 0 4;
        border-bottom: solid #3A3A3A;
    }
    """

    session_name = reactive(None)
    agent_id = reactive(None)
    model = reactive(None)
    state_indicator = reactive("active")  # active, running, paused

    def render(self) -> str:
        if not self.session_name:
            return f"SCTX v{VERSION}  │  No active session  │  /session start  │  /session resume"
        
        state_icon = "●"
        if self.state_indicator == "running":
            state_icon = "↻"
        elif self.state_indicator == "paused":
            state_icon = "○"

        return (
            f"Session: {self.session_name}  │  "
            f"Agent: {self.agent_id or 'None'}  │  "
            f"Model: {self.model or 'None'}  │  "
            f"{state_icon} {self.state_indicator}"
        )
