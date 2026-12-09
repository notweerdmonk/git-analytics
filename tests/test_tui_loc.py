from datetime import date
from typing import Any, Dict, Optional

import pytest
from textual.widgets import Static

from git_analytics.endpoints import Endpoint
from git_analytics.ranges import compute_range
from git_analytics.tui import app as app_module
from git_analytics.tui.app import GitAnalyticsApp
from git_analytics.tui.views.loc import LocView
from git_analytics.tui.widgets import BarChart, LineChart

TODAY = date(2025, 6, 15)
ENDPOINT = Endpoint("tcp", host="127.0.0.1", port=8000)
PAYLOAD: Dict[str, Any] = {
    "language_statistics": {
        "files_extensions_total": {
            "py": {"insertions": 300, "deletions": 40},
            "md": {"insertions": 20, "deletions": 5},
            "js": {"insertions": 50, "deletions": 90},
        }
    },
    "lines_statistics": {
        "items": [
            {"date": "2025-01-01", "lines": 100},
            {"date": "2025-01-02", "lines": 250},
            {"date": "2025-01-03", "lines": 210},
        ]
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
async def test_loc_view_renders_extensions_and_line_charts():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("3")
        await pilot.pause()

        view = app.query_one("#view-loc", LocView)

        chart = view.query_one("#extensions-chart", BarChart)
        rendered = str(chart.render())
        assert rendered.strip()
        assert "py" in rendered

        legend = str(view.query_one("#extensions-legend", Static).render())
        assert "Insertions" in legend
        assert "Deletions" in legend

        line = view.query_one("#loc-chart", LineChart)
        line_rendered = str(line.render())
        assert line_rendered.strip()
        assert "lines" in line_rendered


@pytest.mark.asyncio
async def test_loc_view_handles_a_missing_payload():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider({}))

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("3")
        await pilot.pause()

        view = app.query_one("#view-loc", LocView)
        assert str(view.query_one("#extensions-chart", BarChart).render()).strip()
        assert str(view.query_one("#loc-chart", LineChart).render()).strip()
