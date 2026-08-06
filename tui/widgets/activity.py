# tui/widgets/activity.py

import os
from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static
from textual.containers import VerticalScroll
from tui.config import VERSION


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
        yield Static(f"SCTX v{VERSION}", id="splash-version")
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
        Supports brackets prefixes: [system], [agent], [task], [error], [episode], [artifact].
        """
        scroll = self.query_one("#activity-scroll")

        # Mute the previous most recent message
        existing = scroll.query(".activity-message--recent")
        for msg in existing:
            msg.remove_class("activity-message--recent")
            msg.add_class("activity-message")

        # Determine message category and format it
        msg_str = message.strip()
        prefix_class = "log-default"
        clean_text = message
        
        # Check standard prefixes
        prefixes = {
            "[system]": ("log-system", "  "),
            "[agent]": ("log-agent", "  "),
            "[task]": ("log-task", "→ "),
            "[error]": ("log-error", "✗ "),
            "[episode]": ("log-episode", "◆ "),
            "[artifact]": ("log-artifact", "◈ "),
        }
        
        for pfx, (cls, icon) in prefixes.items():
            if msg_str.startswith(pfx):
                prefix_class = cls
                body = msg_str[len(pfx):].strip()
                clean_text = f"{icon}{body}"
                break

        # Add new message as most recent
        new_msg = Static(
            clean_text,
            classes=f"activity-message activity-message--recent {prefix_class}"
        )
        scroll.mount(new_msg)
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

    def filter_by_category(self, category: str) -> None:
        """
        Show only messages belonging to the given category.
        Hides other messages by setting display = False.
        """
        scroll = self.query_one("#activity-scroll")
        target_class = f"log-{category.lower()}"
        
        for child in scroll.children:
            if child.id == "splash-block":
                continue
            if target_class in child.classes:
                child.display = True
            else:
                child.display = False

    def clear_filters(self) -> None:
        """Restore display of all messages."""
        scroll = self.query_one("#activity-scroll")
        for child in scroll.children:
            child.display = True
