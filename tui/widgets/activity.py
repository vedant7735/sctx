# tui/widgets/activity.py

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static
from textual.containers import VerticalScroll


import os

class SplashBlock(Widget):
    """
    Centered splash block shown on startup.
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.session_info = "Checking SCTX session status..."

    def compose(self) -> ComposeResult:
        logo_text = self._load_logo()
        yield Static(logo_text, id="splash-logo")
        yield Static("SCTX v0.3.0", id="splash-version")
        yield Static(self.session_info, id="splash-info")

    def _load_logo(self) -> str:
        fallback = r"""╔═══════════════════════════════════════╗
║                                       ║
║   ███████╗ ██████╗████████╗██╗  ██╗   ║
║   ██╔════╝██╔════╝╚══██╔══╝╚██╗██╔╝   ║
║   ███████╗██║        ██║    ╚███╔╝    ║
║   ╚════██║██║        ██║    ██╔██╗    ║
║   ███████║╚██████╗   ██║   ██╔╝ ██╗   ║
║   ╚══════╝ ╚═════╝   ╚═╝   ╚═╝  ╚═╝   ║
║                                       ║
╚═══════════════════════════════════════╝"""
        try:
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            path = os.path.join(base_dir, "ascii-text-art-2.txt")
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    content = f.read().strip("\r\n")
                    if content.strip():
                        return content
        except Exception:
            pass
        return fallback

    def update_info(self, info: str) -> None:
        self.session_info = info
        try:
            self.query_one("#splash-info", Static).update(info)
        except Exception:
            pass


class ActivityLog(Widget):
    """
    Scrollable activity log.

    Receives messages from agent worker via add_message().
    Auto-scrolls to bottom on new message.
    Most recent message shown in primary text.
    Previous messages shown in muted text.
    """

    DEFAULT_CSS = """
    ActivityLog {
        height: 1fr;
        background: #202020;
        padding: 1 4;
        border-bottom: solid #3A3A3A;
    }
    """

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="activity-scroll"):
            yield SplashBlock(id="splash-block")

    def add_message(self, message: str) -> None:
        """
        Append a new message to the log.

        Most recent message gets primary color.
        Previous most-recent gets muted.
        """
        scroll = self.query_one("#activity-scroll")

        # Mute the previous most recent message
        existing = scroll.query(".activity-message--recent")
        for msg in existing:
            msg.remove_class("activity-message--recent")
            msg.add_class("activity-message")

        # Add new message as most recent
        new_msg = Static(
            f"  {message}",
            classes="activity-message activity-message--recent"
        )
        scroll.mount(new_msg)

        # Scroll to bottom
        scroll.scroll_end(animate=False)

    def clear(self) -> None:
        """Clear all messages."""
        scroll = self.query_one("#activity-scroll")
        scroll.remove_children()

    def show_splash(self, info_text: str) -> None:
        """Clear the log and show the centered splash block."""
        scroll = self.query_one("#activity-scroll")
        try:
            splash = scroll.query_one("#splash-block", SplashBlock)
            splash.session_info = info_text
            # Remove all other children besides the splash block
            for child in list(scroll.children):
                if child.id != "splash-block":
                    child.remove()
        except Exception:
            self.clear()
            splash = SplashBlock(id="splash-block")
            splash.session_info = info_text
            scroll.mount(splash)
