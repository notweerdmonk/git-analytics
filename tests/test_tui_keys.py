"""Navigation key tests: hjkl, ctrl+d/ctrl+u, r-opens-menu, shift+S."""

from datetime import date
from typing import Any, Dict

import pytest
from textual.widgets import DataTable, ListView, OptionList, Select

from git_analytics.endpoints import Endpoint
from git_analytics.ranges import compute_range
from git_analytics.tui import app as app_module
from git_analytics.tui.app import GitAnalyticsApp
from git_analytics.tui.views.authors import AuthorsView

TODAY = date(2025, 6, 15)
ENDPOINT = Endpoint("tcp", host="127.0.0.1", port=8000)
PAYLOAD: Dict[str, Any] = {
    "authors_statistics": {
        "authors": {
            "Ann": {"commits": 3, "insertions": 100, "deletions": 10},
            "Bob": {"commits": 1, "insertions": 20, "deletions": 40},
        }
    },
    "language_statistics": {
        "files_extensions_by_author": {
            "Ann": {"py": {"insertions": 80, "deletions": 5}},
            "Bob": {"py": {"insertions": 20, "deletions": 40}},
        }
    },
    "commit_type": {"author_commit_type_counter": {"Ann": {"feature": 2}, "Bob": {"fix": 1}}},
    "historical_statistics": {"hour_of_day": {"9": {"Ann": 2}}},
    "commits_summary": {
        "total_number_authors": 2,
        "total_number_commit": 4,
        "date_first_commit": "2025-01-01",
        "date_last_commit": "2025-06-01",
    },
}


class FakeProvider:
    def fetch(self, start, stop):
        return PAYLOAD


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    real = compute_range
    monkeypatch.setattr(app_module, "compute_range", lambda preset: real(preset, today=TODAY))


@pytest.mark.asyncio
async def test_jk_move_the_sidebar_cursor_without_switching_views():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        sidebar.focus()
        await pilot.pause()
        assert sidebar.index == 0

        await pilot.press("j")
        await pilot.pause()
        assert sidebar.index == 1
        assert app.active_view == "overview"

        await pilot.press("k")
        await pilot.pause()
        assert sidebar.index == 0


@pytest.mark.asyncio
async def test_l_is_navigation_in_the_sidebar_but_a_mnemonic_elsewhere():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        sidebar.focus()
        await pilot.pause()

        await pilot.press("l")
        await pilot.pause()
        assert app.active_view == "overview"

        app.query_one("#view-overview").focus()
        await pilot.pause()

        await pilot.press("l")
        await pilot.pause()
        assert app.active_view == "loc"


@pytest.mark.asyncio
async def test_ctrl_d_and_ctrl_u_page_the_active_view():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        view.focus()
        await pilot.pause()
        assert view.scroll_y == 0

        await pilot.press("ctrl+d")
        await pilot.pause()
        after_down = view.scroll_y
        assert after_down > 0

        await pilot.press("ctrl+u")
        await pilot.pause()
        assert view.scroll_y < after_down


@pytest.mark.asyncio
async def test_r_focuses_and_opens_the_range_menu():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        select = app.query_one("#range", Select)
        assert select.expanded is False

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()
        assert select.expanded is True

        options = app.query(OptionList).first()
        highlighted = options.highlighted

        await pilot.press("j")
        await pilot.pause()
        assert options.highlighted == highlighted + 1

        await pilot.press("enter")
        await pilot.pause()
        await pilot.pause()
        assert app.current_preset.key == "months:3"


@pytest.mark.asyncio
async def test_shift_s_shows_and_focuses_the_sidebar():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)

        await pilot.press("s")
        await pilot.pause()
        assert sidebar.display is False

        await pilot.press("S")
        await pilot.pause()
        assert sidebar.display is True
        assert app.focused is sidebar

        await pilot.press("S")
        await pilot.pause()
        assert sidebar.display is True
        assert app.focused is sidebar


@pytest.mark.asyncio
async def test_hjkl_navigate_the_contributions_table():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        table = view.query_one("#contributions-table", DataTable)
        table.focus()
        await pilot.pause()
        assert tuple(table.cursor_coordinate) == (0, 0)

        await pilot.press("l")
        await pilot.pause()
        assert tuple(table.cursor_coordinate) == (0, 1)

        await pilot.press("j")
        await pilot.pause()
        assert tuple(table.cursor_coordinate) == (1, 1)

        await pilot.press("h")
        await pilot.pause()
        assert tuple(table.cursor_coordinate) == (1, 0)

        await pilot.press("k")
        await pilot.pause()
        assert tuple(table.cursor_coordinate) == (0, 0)


@pytest.mark.asyncio
async def test_open_range_menu_gates_app_actions():
    """With the dropdown open, app keys must not leak behind the menu."""
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()

        select = app.query_one("#range", Select)
        assert select.expanded is True

        await pilot.press("a")
        await pilot.pause()
        assert app.active_view == "overview"
        assert select.expanded is True

        await pilot.press("?")
        await pilot.pause()
        assert len(app.screen_stack) == 1
        assert select.expanded is True

        await pilot.press("r")
        await pilot.pause()
        assert select.expanded is True

        await pilot.press("q")
        await pilot.pause()
        assert select.expanded is True

        await pilot.press("escape")
        await pilot.pause()
        assert select.expanded is False


@pytest.mark.asyncio
async def test_nav_keys_are_inert_in_the_help_screen():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("?")
        await pilot.pause()
        assert len(app.screen_stack) == 2

        await pilot.press("j")
        await pilot.press("ctrl+d")
        await pilot.press("l")
        await pilot.pause()

        assert len(app.screen_stack) == 2
        assert app.active_view == "overview"

        await pilot.press("q")
        await pilot.pause()
        assert len(app.screen_stack) == 1


@pytest.mark.asyncio
async def test_ctrl_d_and_ctrl_u_page_the_contributions_table():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        table = view.query_one("#contributions-table", DataTable)
        table.focus()
        await pilot.pause()
        assert tuple(table.cursor_coordinate) == (0, 0)

        await pilot.press("ctrl+d")
        await pilot.pause()
        assert tuple(table.cursor_coordinate) == (1, 0)

        await pilot.press("ctrl+u")
        await pilot.pause()
        assert tuple(table.cursor_coordinate) == (0, 0)


@pytest.mark.asyncio
async def test_nav_keys_at_boundaries_are_harmless():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        sidebar.focus()
        await pilot.pause()

        await pilot.press("k")
        await pilot.press("h")
        await pilot.pause()
        assert sidebar.index == 0
        assert app.active_view == "overview"
