# tui/widgets/suggestion.py

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static
from textual.containers import Vertical, VerticalScroll


class CommandSuggestionPanel(Widget):
    """
    Panel that displays matching command suggestions.
    Contains command names and descriptions.
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.matches = []
        self.selected_index = 0
        self.display = False  # Hidden by default
        self.navigated = False

    def compose(self) -> ComposeResult:
        yield VerticalScroll(id="suggestion-scroll")

    def clear(self) -> None:
        """Clear current suggestions and reset index."""
        self.matches = []
        self.selected_index = 0
        self.navigated = False
        try:
            scroll = self.query_one("#suggestion-scroll")
            scroll.remove_children()
        except Exception:
            pass

    def update_matches(self, matches: list[dict]) -> None:
        """Populate panel with a new list of suggestion matches."""
        self.matches = matches
        self.selected_index = min(self.selected_index, len(matches) - 1)
        if self.selected_index < 0:
            self.selected_index = 0
        self.navigated = False

        # Set panel height dynamically to size to content (each suggestion takes 2 rows)
        num_items = len(matches)
        item_height = 2
        total_height = num_items * item_height
        # Limit to max height of 10 rows
        total_height = min(total_height, 10)
        self.styles.height = total_height

        scroll = self.query_one("#suggestion-scroll")
        scroll.remove_children()

        for idx, match in enumerate(matches):
            cmd = match["command"]
            desc = match["description"]
            
            item = Vertical(
                Static(cmd, classes="suggestion-command"),
                Static(desc, classes="suggestion-description"),
                classes="suggestion-item"
            )
            if idx == self.selected_index:
                item.add_class("selected")
            scroll.mount(item)

    def move_selection(self, direction: int) -> None:
        """Move selected suggestion index by direction (+1 or -1) and scroll it into view."""
        if not self.matches:
            return

        self.navigated = True
        scroll = self.query_one("#suggestion-scroll")
        children = list(scroll.children)
        if not children:
            return

        # Clear old selection class
        if 0 <= self.selected_index < len(children):
            children[self.selected_index].remove_class("selected")

        # Update index
        self.selected_index = (self.selected_index + direction) % len(self.matches)

        # Add new selection class
        if 0 <= self.selected_index < len(children):
            selected_widget = children[self.selected_index]
            selected_widget.add_class("selected")
            # Ensure the selected item is visible in the scroll container
            selected_widget.scroll_visible(animate=False)

    def get_selected_command(self) -> str | None:
        """Return the command string of the currently highlighted suggestion."""
        if 0 <= self.selected_index < len(self.matches):
            return self.matches[self.selected_index]["command"]
        return None
