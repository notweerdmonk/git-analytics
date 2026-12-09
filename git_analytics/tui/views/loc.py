"""Lines of Code view: extensions bar and cumulative LOC line."""

from typing import Any, Dict

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Static

from git_analytics.tui.data import (
    DELETIONS_COLOR,
    INSERTIONS_COLOR,
    extension_totals,
    loc_series,
)
from git_analytics.tui.views.base import BaseView
from git_analytics.tui.widgets import BarChart, Card, LineChart


class LocView(BaseView):
    VIEW_TITLE = "Lines of code"

    def compose(self) -> ComposeResult:
        yield Static(self.VIEW_TITLE, classes="view-title")
        yield Card(
            "Lines insertions & deletions by file extension",
            Vertical(
                BarChart(id="extensions-chart"),
                Static(id="extensions-legend", classes="chart-legend"),
                id="extensions-body",
            ),
            id="extensions-card",
        )
        yield Card(
            "Lines of code over time",
            Vertical(LineChart(id="loc-chart"), id="loc-body"),
            id="loc-card",
        )

    def render_payload(self, payload: Dict[str, Any], range_label: str = "") -> None:
        self.payload = payload

        rows = extension_totals(payload)
        self.query_one("#extensions-chart", BarChart).render_series(
            [row[0] for row in rows],
            [[row[1] for row in rows], [-row[2] for row in rows]],
            [INSERTIONS_COLOR, DELETIONS_COLOR],
            stacked=False,
            orientation="horizontal",
        )
        self.query_one("#extensions-legend", Static).update(
            f"[{INSERTIONS_COLOR}]■[/] Insertions   [{DELETIONS_COLOR}]■[/] Deletions"
        )

        dates, values = loc_series(payload)
        self.query_one("#loc-chart", LineChart).render_series(dates, values, ylabel="lines")
