"""Card container: a title bar plus a body widget."""

from typing import Any

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Static


class Card(Vertical):
    def __init__(self, title: str, body: Any, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._title = title
        self._body = body

    def compose(self) -> ComposeResult:
        yield Static(self._title, classes="card-title")
        yield self._body
