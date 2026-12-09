"""Mouse interaction tests: sidebar, range dropdown, accordion."""

from datetime import date
from typing import Any, Dict, List, Tuple

import pytest
from textual.widgets import Collapsible, ContentSwitcher, Select

from git_analytics.endpoints import Endpoint
from git_analytics.ranges import compute_range
from git_analytics.tui import app as app_module
from git_analytics.tui.app import GitAnalyticsApp
from git_analytics.tui.views.authors import AuthorsView

TODAY = date(2025, 6, 15)
ENDPOINT = Endpoint("tcp", host="127.0.0.1", port=8000)
PAYLOAD: Dict[str, Any] = {
    "authors_statistics": {
        "authors": {"Ann": {"commits": 3, "insertions": 100, "deletions": 10}}
    },
    "language_statistics": {
        "files_extensions_by_author": {"Ann": {"py": {"insertions": 10, "deletions": 2}}}
    },
    "commit_type": {"author_commit_type_counter": {"Ann": {"feature": 1}}},
    "historical_statistics": {"hour_of_day": {"9": {"Ann": 1}}},
    "commits_summary": {
        "total_number_authors": 1,
        "total_number_commit": 3,
        "date_first_commit": "2025-01-01",
        "date_last_commit": "2025-06-01",
    },
}


class FakeProvider:
    def __init__(self) -> None:
        self.calls: List[Tuple[Any, Any]] = []

    def fetch(self, start, stop):
        self.calls.append((start, stop))
        return PAYLOAD


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    real = compute_range
    monkeypatch.setattr(app_module, "compute_range", lambda preset: real(preset, today=TODAY))


@pytest.mark.asyncio
async def test_sidebar_click_switches_view():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.click("#nav-authors")
        await pilot.pause()
        await pilot.pause()

        assert app.query_one("#views", ContentSwitcher).current == "view-authors"


@pytest.mark.asyncio
async def test_accordion_title_click_expands():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        collapsible = view.query_one(Collapsible)
        assert collapsible.collapsed is True

        await pilot.click(collapsible.children[0])
        await pilot.pause()
        await pilot.pause()

        assert collapsible.collapsed is False


@pytest.mark.asyncio
async def test_range_dropdown_click_changes_preset():
    provider = FakeProvider()
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert len(provider.calls) == 1

        select = app.query_one("#range", Select)
        await pilot.click(select)
        await pilot.pause()
        await pilot.pause()
        assert select.expanded is True

        overlay = next(w for w in app.screen.walk_children() if type(w).__name__ == "SelectOverlay")
        # months:3 is preset index 3; one border row above the options.
        await pilot.click(overlay, offset=(2, 4))
        await pilot.pause()
        await pilot.pause()

        assert app.current_preset.key == "months:3"
        assert len(provider.calls) == 2


@pytest.mark.asyncio
async def test_sidebar_click_while_menu_open_dismisses_and_switches():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()

        select = app.query_one("#range", Select)
        assert select.expanded is True

        await pilot.click("#nav-authors")
        await pilot.pause()
        await pilot.pause()

        assert app.active_view == "authors"
        assert select.expanded is False
