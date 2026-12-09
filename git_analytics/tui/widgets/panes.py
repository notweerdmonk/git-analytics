"""Non-view panes: loading, error, and the too-small warning."""

from typing import Any

from rich.markup import escape
from textual.containers import Vertical
from textual.widgets import LoadingIndicator, Static


class LoadingPane(Vertical):
    def compose(self):
        yield LoadingIndicator()
        yield Static("Analyzing repository. Please wait...")


class ErrorPane(Vertical):
    def compose(self):
        yield Static("", id="error-message")
        yield Static("Press R to retry.", id="error-hint")

    def show(self, message: str) -> None:
        self.query_one("#error-message", Static).update(escape(message))


class TooSmall(Static):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__("Terminal too small (minimum 120x40).\nPlease resize the window.", **kwargs)
