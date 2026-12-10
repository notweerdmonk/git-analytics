"""Pane focus tests: ctrl+t cycling, tab chain, focused-pane border tint."""

import threading
from datetime import date
from typing import Any, Dict

import pytest
from textual.widgets import DataTable, ListView, Select

from git_analytics.client import ProviderError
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
async def test_tab_cycles_panes_with_border_tint():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        content = app.query_one("#content")
        # Startup focus is in the main pane, so content starts tinted.
        assert _border_hex(sidebar) == MUTED
        assert _border_hex(content) == PRIMARY

        await pilot.press("tab")
        await pilot.pause()
        assert app.focused is sidebar
        assert _border_hex(sidebar) == PRIMARY
        assert _border_hex(content) == MUTED

        await pilot.press("tab")
        await pilot.pause()
        assert app.focused is not sidebar
        assert _border_hex(content) == PRIMARY
        assert _border_hex(sidebar) == MUTED

        await pilot.press("tab")
        await pilot.pause()
        assert app.focused is sidebar


@pytest.mark.asyncio
async def test_shift_tab_cycles_panes_backwards():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        sidebar.focus()
        await pilot.pause()

        await pilot.press("shift+tab")
        await pilot.pause()
        assert app.focused is not sidebar

        await pilot.press("shift+tab")
        await pilot.pause()
        assert app.focused is sidebar


@pytest.mark.asyncio
async def test_tab_skips_a_hidden_sidebar():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("s")
        await pilot.pause()

        content = app.query_one("#content")
        await pilot.press("tab")
        await pilot.pause()
        assert app.focused is not app.query_one("#range", Select)
        assert _border_hex(content) == PRIMARY


@pytest.mark.asyncio
async def test_tab_from_the_header_reaches_the_sidebar_via_fallback():
    """Outside both panes, Tab falls back to the global chain (header -> ...)."""
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        select = app.query_one("#range", Select)
        sidebar = app.query_one("#sidebar", ListView)
        select.focus()
        await pilot.pause()

        for _ in range(6):
            await pilot.press("tab")
            await pilot.pause()
            if app.focused is sidebar:
                break

        assert app.focused is sidebar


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
        await pilot.press("shift+tab")
        await pilot.pause()
        assert app.focused is not sidebar
        assert _border_hex(content) == PRIMARY

        select.focus()
        await pilot.pause()
        await pilot.press("tab")
        await pilot.pause()
        assert app.focused is sidebar


@pytest.mark.asyncio
async def test_ctrl_t_is_inert_when_the_terminal_is_too_small():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(100, 30)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        await pilot.press("tab")
        await pilot.pause()
        assert app.focused is not sidebar


@pytest.mark.asyncio
async def test_tab_skips_the_content_pane_while_views_are_hidden():
    app = GitAnalyticsApp(ENDPOINT, FailingProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        content = app.query_one("#content")

        await pilot.press("tab")
        await pilot.pause()
        assert app.focused is sidebar
        assert _border_hex(content) == MUTED


def _in_content(app) -> bool:
    focused = app.focused
    if focused is None:
        return False
    content = app.query_one("#content")
    return focused is content or content in focused.ancestors


@pytest.mark.asyncio
async def test_startup_focus_is_in_the_main_pane():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        assert app.focused is not app.query_one("#range", Select)
        assert _in_content(app)


@pytest.mark.asyncio
async def test_range_selection_moves_focus_to_the_main_pane():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()
        await pilot.press("j")
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        assert app.query_one("#range", Select).expanded is False
        assert _in_content(app)


@pytest.mark.asyncio
async def test_repicking_the_same_range_moves_focus_to_the_main_pane():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        await pilot.pause()

        assert _in_content(app)


@pytest.mark.asyncio
async def test_escape_cancel_also_returns_to_the_main_pane():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()

        assert app.query_one("#range", Select).expanded is False
        assert _in_content(app)


@pytest.mark.asyncio
async def test_space_and_hl_cycle_elements_within_the_content_pane():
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

        focused_seen = set()
        for _ in range(12):
            await pilot.press("space")
            await pilot.pause()
            focused_seen.add(app.focused)
            assert _in_content(app)

        assert table in focused_seen

        # Exact equivalences from the same start widget (the table):
        # space == l (next), ctrl+space == h (previous), h undoes l.
        table.focus()
        await pilot.pause()
        await pilot.press("space")
        await pilot.pause()
        after_space = app.focused
        assert after_space is not table

        await pilot.press("ctrl+space")
        await pilot.pause()
        assert app.focused is table

        await pilot.press("l")
        await pilot.pause()
        assert app.focused is after_space

        await pilot.press("h")
        await pilot.pause()
        assert app.focused is table


@pytest.mark.asyncio
async def test_tab_in_the_sidebar_cycles_to_the_content_pane():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        sidebar.focus()
        await pilot.pause()

        await pilot.press("tab")
        await pilot.pause()
        assert app.focused is not sidebar
        assert _in_content(app)

        await pilot.press("shift+tab")
        await pilot.pause()
        assert app.focused is sidebar


@pytest.mark.asyncio
async def test_tab_from_the_header_cycles_to_the_first_pane():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        select = app.query_one("#range", Select)
        select.focus()
        await pilot.pause()

        await pilot.press("tab")
        await pilot.pause()
        assert app.focused is app.query_one("#sidebar", ListView)


@pytest.mark.asyncio
async def test_view_switch_does_not_steal_focus_from_the_range_chooser():
    """Regression: _show_payload must not yank focus on cached re-renders."""
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        select = app.query_one("#range", Select)
        select.focus()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        assert app.active_view == "authors"
        assert app.focused is select


@pytest.mark.asyncio
async def test_tab_away_with_menu_open_keeps_the_destination_focus():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()

        await pilot.press("tab")
        await pilot.pause()
        await pilot.pause()

        assert app.focused is app.query_one("#sidebar", ListView)


@pytest.mark.asyncio
async def test_tab_is_inert_in_the_help_screen():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("?")
        await pilot.pause()
        assert len(app.screen_stack) == 2

        await pilot.press("tab")
        await pilot.press("shift+tab")
        await pilot.pause()
        assert len(app.screen_stack) == 2

        await pilot.press("q")
        await pilot.pause()
        assert len(app.screen_stack) == 1


@pytest.mark.asyncio
async def test_pending_focus_is_cleared_on_the_error_path():
    app = GitAnalyticsApp(ENDPOINT, FailingProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        await pilot.pause()

        assert app._main_focus_pending is False


class GatedProvider:
    """Blocks the first fetch so tests can act during loading."""

    def __init__(self) -> None:
        self.gate = threading.Event()
        self.calls = 0

    def fetch(self, start, stop):
        self.calls += 1
        if self.calls == 1:
            self.gate.wait(5)
        return PAYLOAD


@pytest.mark.asyncio
async def test_selection_during_slow_fetch_still_lands_in_the_main_pane():
    provider = GatedProvider()
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(160, 48)) as pilot:
        await pilot.pause()

        await pilot.press("r")
        await pilot.pause()
        await pilot.press("j")
        await pilot.press("enter")
        await pilot.pause()

        provider.gate.set()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        assert app.current_preset.key == "months:3"
        assert _in_content(app)
        assert app._main_focus_pending is False


@pytest.mark.asyncio
async def test_in_pane_cycle_never_lands_on_the_view_root_void():
    """Regression: the view container was a blank stop before the first
    and after the last real element in the cycle."""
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

        for _ in range(8):
            await pilot.press("space")
            await pilot.pause()
            assert app.focused is not view
            assert _in_content(app)

        # From the view root itself, next goes to the first real element
        # and previous wraps to the last.
        view.focus()
        await pilot.pause()
        await pilot.press("space")
        await pilot.pause()
        assert app.focused is not view

        view.focus()
        await pilot.pause()
        await pilot.press("h")
        await pilot.pause()
        assert app.focused is table


@pytest.mark.asyncio
async def test_view_switch_from_inside_a_view_refocuses_the_new_pane():
    """Regression: switching views with focus inside the outgoing view
    used to leave focus at None (no pane focused)."""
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

        await pilot.press("C")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        assert app.active_view == "commits"
        assert app.focused is app.query_one("#view-commits")


@pytest.mark.asyncio
async def test_space_in_overview_stays_on_the_only_focusable_root():
    """Overview has no highlighted descendants, so the root stays a target."""
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        view = app.query_one("#view-overview")
        assert app.focused is view

        await pilot.press("space")
        await pilot.pause()
        assert app.focused is view

        await pilot.press("h")
        await pilot.pause()
        assert app.focused is view


@pytest.mark.asyncio
async def test_payload_arriving_under_help_does_not_steal_focus():
    """Reload completing under the modal must not move underlying focus."""
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        sidebar.focus()
        await pilot.pause()

        await pilot.press("?")
        await pilot.pause()
        assert len(app.screen_stack) == 2

        await pilot.press("R")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        await pilot.press("q")
        await pilot.pause()
        assert len(app.screen_stack) == 1
        assert app.focused is sidebar


@pytest.mark.asyncio
async def test_reselecting_the_current_view_keeps_focus_in_place():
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

        await pilot.press("A")
        await pilot.pause()
        await pilot.pause()

        assert app.focused is table


class TwoRowProvider:
    def fetch(self, start, stop):
        return dict(
            PAYLOAD,
            authors_statistics={
                "authors": {
                    "Ann": {"commits": 3, "insertions": 100, "deletions": 10},
                    "Bob": {"commits": 1, "insertions": 20, "deletions": 40},
                }
            },
        )


@pytest.mark.asyncio
async def test_shift_jk_and_page_keys_scroll_the_pane_not_the_cursor():
    app = GitAnalyticsApp(ENDPOINT, TwoRowProvider())

    async def until(predicate) -> bool:
        for _ in range(40):
            await pilot.pause()
            if predicate():
                return True
        return predicate()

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

        # Park the cursor mid-table, then return the view to the top so
        # pane scrolling has room to move.
        await pilot.press("j")
        await pilot.pause()
        assert tuple(table.cursor_coordinate) == (1, 0)
        view.scroll_home(animate=False)
        await pilot.pause()
        assert view.scroll_y == 0

        await pilot.press("J")
        assert await until(lambda: view.scroll_y > 0)
        after_j = view.scroll_y
        assert tuple(table.cursor_coordinate) == (1, 0)

        await pilot.press("pagedown")
        assert await until(lambda: view.scroll_y > after_j)
        after_page = view.scroll_y
        assert tuple(table.cursor_coordinate) == (1, 0)

        await pilot.press("K")
        assert await until(lambda: view.scroll_y < after_page)
        after_k = view.scroll_y
        assert tuple(table.cursor_coordinate) == (1, 0)

        await pilot.press("pageup")
        assert await until(lambda: view.scroll_y < after_k)
        assert tuple(table.cursor_coordinate) == (1, 0)


@pytest.mark.asyncio
async def test_sidebar_page_keys_are_noops_when_the_list_fits():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        sidebar = app.query_one("#sidebar", ListView)
        sidebar.focus()
        await pilot.pause()
        index_before = sidebar.index

        await pilot.press("J")
        await pilot.pause()
        await pilot.press("pagedown")
        await pilot.pause()

        assert sidebar.index == index_before


@pytest.mark.asyncio
async def test_pane_scroll_keys_work_from_the_view_root():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        assert app.focused is view

        await pilot.press("pagedown")
        for _ in range(40):
            await pilot.pause()
            if view.scroll_y > 0:
                break
        assert view.scroll_y > 0


@pytest.mark.asyncio
async def test_pane_scroll_keys_are_inert_behind_the_help_modal():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        y_before = view.scroll_y

        await pilot.press("?")
        await pilot.pause()
        for key in ("J", "K", "pagedown", "pageup"):
            await pilot.press(key)
            await pilot.pause()
            assert len(app.screen_stack) == 2
            assert view.scroll_y == y_before


@pytest.mark.asyncio
async def test_pagedown_pages_the_open_dropdown_like_ctrl_d():
    """Pinned fallthrough: with the menu open PgDn pages its highlight
    (matching ctrl+d), it does not scroll the pane behind it."""
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()

        from textual.widgets import OptionList

        options = app.query(OptionList).first()
        highlighted = options.highlighted

        await pilot.press("pagedown")
        await pilot.pause()
        assert app.query_one("#range", Select).expanded is True
        assert options.highlighted > highlighted
