from datetime import date
from typing import Any, Dict, Optional

import pytest
from textual.widgets import Static

from git_analytics.endpoints import Endpoint
from git_analytics.ranges import compute_range
from git_analytics.tui import app as app_module
from git_analytics.tui.app import GitAnalyticsApp
from git_analytics.tui.views.commits import CommitsView
from git_analytics.tui.widgets import BarChart

TODAY = date(2025, 6, 15)
ENDPOINT = Endpoint("tcp", host="127.0.0.1", port=8000)
PAYLOAD: Dict[str, Any] = {
    "historical_statistics": {
        "hour_of_day": {"0": {"Ann": 1}, "9": {"Ann": 2}, "10": {"Bob": 1}},
        "day_of_week": {"Monday": {"Ann": 3}, "Sunday": {"Bob": 2}},
        "day_of_month": {"1": {"Ann": 1}, "15": {"Bob": 4}},
    }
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
async def test_commits_view_renders_all_three_charts():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("4")
        await pilot.pause()

        view = app.query_one("#view-commits", CommitsView)

        for prefix in ("hour", "weekday", "day"):
            chart = view.query_one(f"#{prefix}-chart", BarChart)
            assert str(chart.render()).strip()

            legend = str(view.query_one(f"#{prefix}-legend", Static).render())
            assert "Ann" in legend
            assert "Bob" in legend


@pytest.mark.asyncio
async def test_commits_view_handles_a_missing_payload():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider({}))

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("4")
        await pilot.pause()

        view = app.query_one("#view-commits", CommitsView)
        for prefix in ("hour", "weekday", "day"):
            assert str(view.query_one(f"#{prefix}-chart", BarChart).render()).strip()
            assert str(view.query_one(f"#{prefix}-legend", Static).render()).strip()
