"""Pane focus tests: ctrl+t cycling, tab chain, focused-pane border tint."""

from datetime import date
from typing import Any, Dict

import pytest
from textual.widgets import ListView, Select

from git_analytics.client import ProviderError
from git_analytics.endpoints import Endpoint
from git_analytics.ranges import compute_range
from git_analytics.tui import app as app_module
from git_analytics.tui.app import GitAnalyticsApp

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

MUTED = "#495057"
PRIMARY = "#0d6efd"


class FakeProvider:
    def fetch(self, start, stop):
        return PAYLOAD


class FailingProvider:
    def fetch(self, start, stop):
        raise ProviderError("boom")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    real = compute_range
    monkeypatch.setattr(app_module, "compute_range", lambda preset: real(preset, today=TODAY))


def _border_hex(widget) -> str:
    return widget.styles.border.top[1].hex.lower()


@pytest.mark.asyncio
async def test_ctrl_t_cycles_sidebar_and_content_with_border_tint():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        content = app.query_one("#content")
        assert _border_hex(sidebar) == MUTED
        assert _border_hex(content) == MUTED

        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.focused is sidebar
        assert _border_hex(sidebar) == PRIMARY
        assert _border_hex(content) == MUTED

        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.focused is not sidebar
        assert _border_hex(content) == PRIMARY
        assert _border_hex(sidebar) == MUTED

        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.focused is sidebar


@pytest.mark.asyncio
async def test_ctrl_shift_t_cycles_backwards():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        sidebar.focus()
        await pilot.pause()

        await pilot.press("ctrl+shift+t")
        await pilot.pause()
        assert app.focused is not sidebar

        await pilot.press("ctrl+shift+t")
        await pilot.pause()
        assert app.focused is sidebar


@pytest.mark.asyncio
async def test_ctrl_t_skips_a_hidden_sidebar():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("s")
        await pilot.pause()

        content = app.query_one("#content")
        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.focused is not app.query_one("#range", Select)
        assert _border_hex(content) == PRIMARY


@pytest.mark.asyncio
async def test_tab_chain_reaches_sidebar_and_range_select():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        seen_ids = set()
        for _ in range(8):
            await pilot.press("tab")
            await pilot.pause()
            seen_ids.add(getattr(app.focused, "id", None))

        assert "sidebar" in seen_ids
        assert "range" in seen_ids


@pytest.mark.asyncio
async def test_cycle_from_the_header_obeys_direction():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        content = app.query_one("#content")
        select = app.query_one("#range", Select)

        select.focus()
        await pilot.pause()
        await pilot.press("ctrl+shift+t")
        await pilot.pause()
        assert app.focused is not sidebar
        assert _border_hex(content) == PRIMARY

        select.focus()
        await pilot.pause()
        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.focused is sidebar


@pytest.mark.asyncio
async def test_ctrl_t_is_inert_when_the_terminal_is_too_small():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(100, 30)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.focused is not sidebar


@pytest.mark.asyncio
async def test_ctrl_t_skips_the_content_pane_while_views_are_hidden():
    app = GitAnalyticsApp(ENDPOINT, FailingProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        content = app.query_one("#content")

        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.focused is sidebar
        assert _border_hex(content) == MUTED
