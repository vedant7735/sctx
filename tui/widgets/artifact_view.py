# tui/widgets/artifact_view.py

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static
from textual.containers import VerticalScroll

class ArtifactViewOverlay(Widget):
    """
    A full-width temporary overlay widget that displays the contents of an artifact
    within a single-line border box and is scrollable via programmatically dispatched keys.
    """

    DEFAULT_CSS = """
    ArtifactViewOverlay {
        height: 1fr;
        background: #202020;
        border: solid #3A3A3A;
        padding: 0 1;
        color: #D0D0D0;
        layout: vertical;
    }

    #artifact-header {
        color: #808080;
        margin-bottom: 1;
        height: 1;
    }

    #artifact-scroll-container {
        height: 1fr;
        background: #1A1A1A;
        border: solid #2A2A2A;
        padding: 1 2;
        scrollbar-background: #1A1A1A;
        scrollbar-color: #3A3A3A;
    }

    #artifact-text-content {
        width: 100%;
        height: auto;
        color: #CDCDCD;
    }
    """

    def __init__(self, filepath: str, content: str, **kwargs):
        super().__init__(**kwargs)
        self.filepath = filepath
        self.content = content

    def compose(self) -> ComposeResult:
        yield Static(
            f"Viewing: {self.filepath}  │  Esc/Back: Close  │  S: Save Locally",
            id="artifact-header"
        )
        with VerticalScroll(id="artifact-scroll-container"):
            yield Static(self.content, id="artifact-text-content")

    def scroll_up(self) -> None:
        try:
            container = self.query_one("#artifact-scroll-container", VerticalScroll)
            container.scroll_relative(y=-1, animate=False)
        except Exception:
            pass

    def scroll_down(self) -> None:
        try:
            container = self.query_one("#artifact-scroll-container", VerticalScroll)
            container.scroll_relative(y=1, animate=False)
        except Exception:
            pass

    def scroll_page_up(self) -> None:
        try:
            container = self.query_one("#artifact-scroll-container", VerticalScroll)
            container.scroll_relative(y=-10, animate=False)
        except Exception:
            pass

    def scroll_page_down(self) -> None:
        try:
            container = self.query_one("#artifact-scroll-container", VerticalScroll)
            container.scroll_relative(y=10, animate=False)
        except Exception:
            pass

    def prompt_save_local(self) -> None:
        from tui.screens.save_artifact import SaveArtifactDialog
        import os
        filename = os.path.basename(self.filepath)
        self.app.push_screen(
            SaveArtifactDialog(default_path=filename),
            callback=self.save_artifact_locally
        )

    def save_artifact_locally(self, dest_path: str | None) -> None:
        if not dest_path:
            return
        try:
            with open(dest_path, "w", encoding="utf-8") as f:
                f.write(self.content)
            
            # Access ActivityLog of the parent screen to log success
            from tui.widgets.activity import ActivityLog
            try:
                log = self.app.screen.query_one(ActivityLog)
                log.add_message(f"[system] Artifact successfully saved to local file: {dest_path}")
            except Exception:
                pass
        except Exception as e:
            from tui.widgets.activity import ActivityLog
            try:
                log = self.app.screen.query_one(ActivityLog)
                log.add_message(f"[error] Failed to save artifact to {dest_path}: {e}")
            except Exception:
                pass
