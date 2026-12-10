"""Commits view: hour of day, weekday, day of month per author."""

from typing import Any, Dict, List, Tuple

from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Static

from git_analytics.tui.data import (
    author_colors,
    day_of_month_series,
    hour_series,
    weekday_series,
)
from git_analytics.tui.views.base import BaseView
from git_analytics.tui.widgets import BarChart, Card


class CommitsView(BaseView):
    VIEW_TITLE = "Commits"

    def compose(self) -> ComposeResult:
        yield Static(self.VIEW_TITLE, classes="view-title")
        yield self._chart_card("Commits by hour of day per author", "hour", "hour-card")
        yield self._chart_card("Commit by day of week per author", "weekday", "weekday-card")
        yield self._chart_card("Commit by day of month per author", "day", "day-card")

    @staticmethod
    def _chart_card(title: str, prefix: str, card_id: str) -> Card:
        return Card(
            title,
            Vertical(
                BarChart(id=f"{prefix}-chart"),
                Static(id=f"{prefix}-legend", classes="chart-legend"),
                id=f"{prefix}-body",
            ),
            id=card_id,
        )

    def render_payload(self, payload: Dict[str, Any], range_label: str = "") -> None:
        self.payload = payload
        self._render_chart("hour", hour_series(payload))
        self._render_chart("weekday", weekday_series(payload))
        self._render_chart("day", day_of_month_series(payload))

    def _render_chart(
        self,
        prefix: str,
        series: Tuple[List[str], List[str], List[List[int]]],
    ) -> None:
        labels, names, rows = series
        colors = author_colors(names)
        self.query_one(f"#{prefix}-chart", BarChart).render_series(
            labels,
            rows,
            [colors[name] for name in names],
            ylabel="commits",
        )
        legend = "  ".join(f"[{colors[name]}]■[/] {escape(name)}" for name in names)
        self.query_one(f"#{prefix}-legend", Static).update(legend or "no data")
