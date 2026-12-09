"""Shared view base class.

Each view receives the whole JSON payload and renders what it needs. Views
are scrollable containers so the content fits any supported height without
horizontal scrolling.
"""

from typing import Any, Dict, Optional

from textual.containers import VerticalScroll
from textual.widgets import Static


class BaseView(VerticalScroll):
    VIEW_TITLE = ""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.payload: Optional[Dict[str, Any]] = None

    def compose(self):
        yield Static(self.VIEW_TITLE, classes="view-title")
        yield Static("", classes="view-body")

    def render_payload(self, payload: Dict[str, Any], range_label: str = "") -> None:
        self.payload = payload
        self.query_one(".view-body", Static).update(f"{len(payload)} data sections loaded.")
