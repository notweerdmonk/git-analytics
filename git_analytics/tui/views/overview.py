"""Overview view: summary, bus factor, weekly commit types."""

from typing import Any, Dict, List

from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Static

from git_analytics.tui.data import (
    COMMIT_TYPE_COLORS,
    branch,
    bus_factor,
    bus_factor_style,
    summary,
    weekly_commit_types,
)
from git_analytics.tui.views.base import BaseView
from git_analytics.tui.widgets import BarChart, Card

MISSING = "—"

BUS_FACTOR_TOOLTIP = (
    "The bus factor is a measurement of the risk resulting from information and capabilities "
    "not being shared among team members. It indicates the minimum number of developers that "
    "have to leave a project before the project becomes incapacitated."
)
WEEKLY_TOOLTIP = (
    "Number of commits per week, grouped by type (feature, fix, docs, style, refactor, test, "
    "chore, wip, merge). A commit can belong to one or more types."
)


class StatsPanel(Static):
    def render_summary(self, payload: Dict[str, Any], range_label: str) -> None:
        values = summary(payload)
        branch_name = branch(payload)
        lines: List[str] = [f"[b]Summary[/b] ({range_label.lower()})"]
        if branch_name:
            lines.append(f"[b]Branch:[/b] {escape(str(branch_name))}")
        lines.extend(
            [
                f"[b]Contributors:[/b] {values.get('total_number_authors', MISSING)}",
                f"[b]Commits:[/b] {values.get('total_number_commit', MISSING)}",
                f"[b]First commit:[/b] {escape(str(values.get('date_first_commit', MISSING)))}",
                f"[b]Last commit:[/b] {escape(str(values.get('date_last_commit', MISSING)))}",
            ]
        )
        self.update("\n".join(lines))


class BusFactorBadge(Static):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.tooltip = BUS_FACTOR_TOOLTIP

    def render_value(self, value: int) -> None:
        self.update(f"\n{value}")
        for style in ("danger", "warning", "success"):
            self.remove_class(style)
        self.add_class(bus_factor_style(value))


class OverviewView(BaseView):
    VIEW_TITLE = "Overview"

    def compose(self) -> ComposeResult:
        yield Static(self.VIEW_TITLE, classes="view-title")
        with Horizontal(id="overview-top"):
            yield Card("General statistics", StatsPanel(id="stats-panel"), id="general-stats")
            yield Card("Bus Factor", BusFactorBadge(id="bus-factor"), id="bus-factor-card")
        weekly_body = Vertical(BarChart(id="weekly-chart"), Static(id="weekly-legend"), id="weekly-body")
        yield Card("Weekly commit types", weekly_body, id="weekly-card")

    def render_payload(self, payload: Dict[str, Any], range_label: str = "") -> None:
        self.payload = payload
        self.query_one("#stats-panel", StatsPanel).render_summary(payload, range_label)
        self.query_one("#bus-factor", BusFactorBadge).render_value(bus_factor(payload))

        weeks, rows = weekly_commit_types(payload)
        names = list(rows)
        self.query_one("#weekly-chart", BarChart).render_series(
            weeks,
            [rows[name] for name in names],
            [COMMIT_TYPE_COLORS.get(name, "#dee2e6") for name in names],
            ylabel="commits",
        )
        legend = "  ".join(f"[{COMMIT_TYPE_COLORS.get(name, '#dee2e6')}]■[/] {escape(name)}" for name in names)
        self.query_one("#weekly-legend", Static).update(legend or "no data")
