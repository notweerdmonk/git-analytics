"""Stats pane: working-tree extensions from additional_data.extension_stats."""

from datetime import date
from typing import Any, Dict, Optional

import pytest
from textual.widgets import ListView, Static

from git_analytics.endpoints import Endpoint
from git_analytics.ranges import compute_range
from git_analytics.tui import app as app_module
from git_analytics.tui.app import GitAnalyticsApp
from git_analytics.tui.data import working_tree_extensions
from git_analytics.tui.views.stats import StatsView
from git_analytics.tui.widgets import BarChart

TODAY = date(2025, 6, 15)
ENDPOINT = Endpoint("tcp", host="127.0.0.1", port=8000)
BASE: Dict[str, Any] = {
    "commits_summary": {
        "total_number_authors": 1,
        "total_number_commit": 3,
        "date_first_commit": "2025-01-01",
        "date_last_commit": "2025-06-01",
    }
}
WITH_STATS: Dict[str, Any] = {
    **BASE,
    "additional_data": {
        "name_branch": "main",
        "name_repo": "repo",
        "extension_stats": {"py": [10, 120], "md": [2, 30], "empty": [0, 0]},
    },
}


class FakeProvider:
    def __init__(self, payload: Optional[Dict[str, Any]] = None) -> None:
        self.payload = BASE if payload is None else payload

    def fetch(self, start, stop):
        return self.payload


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    real = compute_range
    monkeypatch.setattr(app_module, "compute_range", lambda preset: real(preset, today=TODAY))


def test_working_tree_extensions_parses_pairs_sorted_by_lines():
    payload = {
        "additional_data": {
            "extension_stats": {
                "py": [3, 120],
                "md": [1, 30],
                "zero": [0, 0],
                "bad": "nope",
                "short": [1],
            }
        }
    }

    assert working_tree_extensions(payload) == [("py", 3, 120), ("md", 1, 30)]


def test_working_tree_extensions_missing_key_is_empty():
    assert working_tree_extensions({}) == []
    assert working_tree_extensions({"additional_data": {}}) == []
    assert working_tree_extensions({"additional_data": None}) == []


@pytest.mark.asyncio
async def test_stats_view_renders_chart_and_summary():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider(WITH_STATS))

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("5")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-stats", StatsView)
        chart = view.query_one("#stats-chart", BarChart)
        assert chart.display is True
        assert str(chart.render()).strip()

        summary = str(view.query_one("#stats-summary", Static).render())
        assert "2 extensions" in summary
        assert "12 files" in summary
        assert "150 lines" in summary
        assert view.query_one("#stats-empty").display is False


@pytest.mark.asyncio
async def test_stats_view_shows_placeholder_while_stats_absent():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider(BASE))

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("T")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-stats", StatsView)
        assert view.query_one("#stats-chart", BarChart).display is False
        empty = view.query_one("#stats-empty", Static)
        assert empty.display is True
        assert "available yet" in str(empty.render())


@pytest.mark.asyncio
async def test_stats_navigation_and_sidebar_entry():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider(WITH_STATS))

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        assert len(list(sidebar.query("ListItem"))) == 5

        await pilot.press("T")
        await pilot.pause()
        assert app.active_view == "stats"
        assert sidebar.index == 4
