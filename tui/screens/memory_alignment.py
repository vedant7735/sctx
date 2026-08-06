# tui/screens/memory_alignment.py

import os
import httpx
from datetime import datetime
from textual.app import ComposeResult
from textual.screen import Screen, ModalScreen
from textual.widgets import Static, ListView, ListItem, Input, Button, RadioSet, RadioButton
from textual.containers import Vertical, Horizontal, Grid
from textual import on, work


class AlignmentAnnotationDialog(ModalScreen):
    """
    Modal dialog to annotate a memory item.
    Prompts for status selection and annotation notes.
    """

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
        ("ctrl+s", "submit", "Save Annotation"),
    ]

    def __init__(self, item_name: str):
        super().__init__()
        self.item_name = item_name

    def compose(self) -> ComposeResult:
        yield Vertical(
            Static(f"  Annotate Memory Item: {self.item_name}", id="align-dialog-title"),
            Static("  ─" * 24, id="align-dialog-separator"),
            Static("  Status:", classes="dialog-label"),
            RadioSet(
                RadioButton("Still Valid", id="status-valid", value=True),
                RadioButton("Outdated", id="status-outdated"),
                RadioButton("Incorrect", id="status-incorrect"),
                id="status-radio-set"
            ),
            Static("  Annotation Notes:", classes="dialog-label"),
            Input(
                placeholder="e.g. Obsoleted by structural refactoring in Phase 4",
                id="annotation-notes-input",
                classes="dialog-input"
            ),
            Horizontal(
                Button("Submit", id="btn-align-submit"),
                Button("Cancel", id="btn-align-cancel"),
                classes="setup-form-actions"
            ),
            id="align-dialog"
        )

    def on_mount(self) -> None:
        self.query_one("#annotation-notes-input", Input).focus()

    def action_submit(self) -> None:
        notes = self.query_one("#annotation-notes-input", Input).value.strip()
        if not notes:
            return
        
        radio_set = self.query_one("#status-radio-set", RadioSet)
        if radio_set.pressed_index == 0:
            status = "still valid"
        elif radio_set.pressed_index == 1:
            status = "outdated"
        else:
            status = "incorrect"
            
        self.dismiss({"status": status, "notes": notes})

    def action_cancel(self) -> None:
        self.dismiss(None)

    @on(Button.Pressed)
    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-align-submit":
            self.action_submit()
        elif event.button.id == "btn-align-cancel":
            self.action_cancel()

    @on(Input.Submitted, "#annotation-notes-input")
    def on_input_submitted(self) -> None:
        self.action_submit()


class MemoryAlignmentScreen(Screen):
    """
    Dedicated interactive workspace for human memory alignment.
    Displays list of episodes and artifacts, with annotation capabilities.
    """

    BINDINGS = [
        ("escape", "dismiss_screen", "Back"),
    ]

    def __init__(self, session_id: str, agent_id: str):
        super().__init__()
        self.session_id = session_id
        self.agent_id = agent_id or "gemini_001"
        self.items_data = [] # Stores raw list of item dicts
        self.selected_item = None

    def compose(self) -> ComposeResult:
        yield Static(
            f"SCTX Memory Alignment Workspace  │  Session: {self.session_id}  │  Esc: Back  │  Enter: Annotate",
            id="alignment-header"
        )
        yield Horizontal(
            Vertical(
                Static("Memory Items", classes="pane-title"),
                ListView(id="alignment-items-list"),
                id="alignment-left-pane"
            ),
            Vertical(
                Static("Details", classes="pane-title"),
                Static("", id="alignment-detail-text"),
                id="alignment-right-pane"
            ),
            id="alignment-layout"
        )

    def on_mount(self) -> None:
        self.load_items()

    @work
    async def load_items(self) -> None:
        """Fetch episodes and artifacts from the backend and populate the list."""
        items_list = self.query_one("#alignment-items-list", ListView)
        items_list.clear()
        self.items_data = []
        
        detail = self.query_one("#alignment-detail-text", Static)
        detail.update("Loading memory items from backend...")

        try:
            async with httpx.AsyncClient() as client:
                # 1. Fetch episodes
                rep = await client.get(f"http://127.0.0.1:8000/episodes?session_id={self.session_id}", timeout=5.0)
                if rep.status_code == 200:
                    episodes = rep.json()
                    for ep in episodes:
                        content = ep.get("content") or {}
                        summary = content.get("summary", "")
                        label = f"[Episode] {ep['id']} ({content.get('type', 'unknown')})"
                        self.items_data.append({
                            "type": "episode",
                            "id": ep["id"],
                            "label": label,
                            "summary": summary,
                            "detail": content.get("detail", ""),
                            "created_at": ep["created_at"],
                            "raw_content": summary + "\n\n" + content.get("detail", "")
                        })

                # 2. Fetch artifacts
                rep = await client.get(f"http://127.0.0.1:8000/artifacts?session_id={self.session_id}", timeout=5.0)
                if rep.status_code == 200:
                    artifacts = rep.json()
                    for art in artifacts:
                        label = f"[Artifact] {art['path']} ({art['category']})"
                        self.items_data.append({
                            "type": "artifact",
                            "id": art["path"],
                            "label": label,
                            "category": art["category"],
                            "size": art["size"],
                            "created_at": art["modified_at"],
                            "path": art["path"]
                        })

        except Exception as e:
            detail.update(f"Error loading items: {e}")
            return

        if not self.items_data:
            detail.update("No memory items found in this session.")
            return

        # Populate ListView
        for idx, item in enumerate(self.items_data):
            items_list.append(ListItem(Static(item["label"]), id=f"item-idx-{idx}"))

        items_list.focus()
        self.update_detail_view(0)

    @on(ListView.Highlighted, "#alignment-items-list")
    def on_item_selected(self, event: ListView.Highlighted) -> None:
        """Called when user highlights a different item in the list."""
        if not event.item or not event.item.id:
            return
        idx = int(event.item.id.split("-")[-1])
        self.update_detail_view(idx)

    def update_detail_view(self, idx: int) -> None:
        if 0 <= idx < len(self.items_data):
            self.selected_item = self.items_data[idx]
            item = self.selected_item
            detail = self.query_one("#alignment-detail-text", Static)
            
            if item["type"] == "episode":
                text = (
                    f"ID:         {item['id']}\n"
                    f"Type:       Episode\n"
                    f"Created At: {item['created_at']}\n"
                    f"Summary:    {item['summary']}\n"
                    f"─" * 40 + "\n"
                    f"Detail:\n{item['detail']}"
                )
                detail.update(text)
            else:
                text = (
                    f"Path:       {item['path']}\n"
                    f"Type:       Artifact\n"
                    f"Category:   {item['category']}\n"
                    f"Size:       {item['size']} Bytes\n"
                    f"Modified:   {item['created_at']}\n"
                    f"─" * 40 + "\n"
                    f"Press Enter to Annotate this file, or view its contents via '/artifact view'."
                )
                detail.update(text)

    @on(ListView.Selected, "#alignment-items-list")
    def on_item_submitted(self) -> None:
        """Called when user presses Enter on an item."""
        if not self.selected_item:
            return
        
        name = self.selected_item["id"]
        self.app.push_screen(
            AlignmentAnnotationDialog(item_name=name),
            callback=self.on_annotation_submitted
        )

    @work
    async def on_annotation_submitted(self, result: dict | None) -> None:
        """Callback when user saves the annotation modal."""
        if not result or not self.selected_item:
            return
        
        status = result["status"]
        notes = result["notes"]
        item = self.selected_item
        
        # Prepare episode values
        summary = f"Memory Alignment: Annotated {item['id']} as {status}"
        detail_text = (
            f"Status: {status}\n"
            f"Notes: {notes}\n"
            f"Item: {item['type']} at {item['id']}"
        )
        
        detail = self.query_one("#alignment-detail-text", Static)
        detail.update("Saving annotation episode...")

        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    "http://127.0.0.1:8000/episodes",
                    json={
                        "session_id": self.session_id,
                        "agent_id": self.agent_id,
                        "type": "continuity_discovery",
                        "summary": summary,
                        "detail": detail_text
                    },
                    timeout=5.0
                )
                if r.status_code == 200:
                    # Success, reload items to show the new episode
                    await self.load_items()
                else:
                    detail.update(f"Error saving annotation: HTTP {r.status_code} - {r.text}")
        except Exception as e:
            detail.update(f"Connection error: {e}")

    def action_dismiss_screen(self) -> None:
        self.dismiss()
