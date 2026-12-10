"""Stats view: working-tree extension totals (background-computed)."""

from typing import Any, Dict

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Static

from git_analytics.tui.data import working_tree_extensions
from git_analytics.tui.views.base import BaseView
from git_analytics.tui.widgets import BarChart, Card

LINES_COLOR = "#74c0fc"

EMPTY_TEXT = (
    "Extension statistics aren't available yet "
    "(still computing in the background, or this server doesn't provide them; press R to reload)."
)


class StatsView(BaseView):
    VIEW_TITLE = "Stats"

    def compose(self) -> ComposeResult:
        yield Static(self.VIEW_TITLE, classes="view-title")
        yield Card(
            "Working tree by file extension",
            Vertical(
                Static("", id="stats-summary"),
                BarChart(id="stats-chart"),
                Static(EMPTY_TEXT, id="stats-empty"),
                Static(id="stats-legend", classes="chart-legend"),
                id="stats-body",
            ),
            id="stats-card",
        )

    def render_payload(self, payload: Dict[str, Any], range_label: str = "") -> None:
        self.payload = payload

        rows = working_tree_extensions(payload)
        chart = self.query_one("#stats-chart", BarChart)
        summary = self.query_one("#stats-summary", Static)
        empty = self.query_one("#stats-empty", Static)
        legend = self.query_one("#stats-legend", Static)

        if not rows:
            chart.display = False
            summary.update("")
            legend.update("")
            empty.display = True
            return

        empty.display = False
        chart.display = True
        chart.render_series(
            [row[0] for row in rows],
            [[row[2] for row in rows]],
            [LINES_COLOR],
            stacked=False,
            orientation="horizontal",
            ylabel="lines",
        )
        total_files = sum(row[1] for row in rows)
        total_lines = sum(row[2] for row in rows)
        summary.update(f"{len(rows)} extensions \u00b7 {total_files:,} files \u00b7 {total_lines:,} lines")
        legend.update(f"[{LINES_COLOR}]\u25a0[/] Lines")
