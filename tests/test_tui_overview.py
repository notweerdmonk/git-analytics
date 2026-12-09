from datetime import date
from typing import Any, Dict, Optional

import pytest

from git_analytics.endpoints import Endpoint
from git_analytics.ranges import compute_range
from git_analytics.tui import app as app_module
from git_analytics.tui.app import GitAnalyticsApp
from git_analytics.tui.views.overview import BusFactorBadge, StatsPanel
from git_analytics.tui.widgets import StackedBarChart

TODAY = date(2025, 6, 15)
ENDPOINT = Endpoint("tcp", host="127.0.0.1", port=8000)
PAYLOAD: Dict[str, Any] = {
    "commits_summary": {
        "total_number_authors": 3,
        "total_number_commit": 120,
        "date_first_commit": "2024-01-02",
        "date_last_commit": "2025-06-01",
    },
    "additional_data": {"name_branch": "feature/tui"},
    "post_data": {"bus_factor": 2},
    "commit_type": {
        "commit_type_by_week": {
            "2025-W20": {"feature": 2, "fix": 1},
            "2025-W21": {"fix": 3},
        }
    },
}


class FakeProvider:
    def __init__(self, payload: Optional[Dict[str, Any]] = None) -> None:
        self.payload = PAYLOAD if payload is None else payload

    def fetch(self, start, stop):
        return self.payload


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    real = compute_range
    monkeypatch.setattr(app_module, "compute_range", lambda preset: real(preset, today=TODAY))


@pytest.mark.asyncio
async def test_overview_renders_summary_branch_and_bus_factor():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        stats = str(app.query_one("#stats-panel", StatsPanel).render())
        assert "Summary (last month)" in stats
        assert "Branch: feature/tui" in stats
        assert "Contributors: 3" in stats
        assert "Commits: 120" in stats
        assert "First commit: 2024-01-02" in stats
        assert "Last commit: 2025-06-01" in stats

        badge = app.query_one("#bus-factor", BusFactorBadge)
        assert str(badge.content).strip() == "2"
        assert badge.has_class("warning")


@pytest.mark.asyncio
async def test_overview_bus_factor_colors():
    for value, style in ((1, "danger"), (2, "warning"), (3, "success")):
        payload = dict(PAYLOAD, post_data={"bus_factor": value})
        app = GitAnalyticsApp(ENDPOINT, FakeProvider(payload))

        async with app.run_test(size=(120, 40)) as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()

            badge = app.query_one("#bus-factor", BusFactorBadge)
            assert badge.has_class(style)


@pytest.mark.asyncio
async def test_overview_weekly_chart_renders():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        chart = app.query_one("#weekly-chart", StackedBarChart)
        assert str(chart.render()).strip()

        legend = str(app.query_one("#weekly-legend").render())
        assert "feature" in legend
        assert "fix" in legend


@pytest.mark.asyncio
async def test_overview_missing_sections_use_placeholders():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider({}))

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        stats = str(app.query_one("#stats-panel", StatsPanel).render())
        assert "Contributors: —" in stats
        assert "Commits: —" in stats
        assert "Branch:" not in stats
        assert "—" in stats

        chart = app.query_one("#weekly-chart", StackedBarChart)
        assert str(chart.render()).strip()
