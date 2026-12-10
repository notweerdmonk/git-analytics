import threading
from datetime import date
from typing import Any, Dict, Optional

import pytest
from textual.widgets import ContentSwitcher, ListView, Static

from git_analytics.client import HttpStatsProvider, ProviderError
from git_analytics.endpoints import Endpoint
from git_analytics.ranges import DEFAULT_PRESET, compute_range, get_preset
from git_analytics.tui import app as app_module
from git_analytics.tui.app import GitAnalyticsApp, HelpScreen
from git_analytics.tui.views import OverviewView

TODAY = date(2025, 6, 15)
ENDPOINT = Endpoint("tcp", host="127.0.0.1", port=8000)
PAYLOAD: Dict[str, Any] = {
    "commits_summary": {"total_number_commit": 3},
    "post_data": {"bus_factor": 2},
}


class FakeProvider:
    def __init__(self, payload: Optional[Dict[str, Any]] = None, error: Optional[Exception] = None) -> None:
        self.payload = PAYLOAD if payload is None else payload
        self.error = error
        self.calls: list = []
        self.gate: Optional[threading.Event] = None

    def fetch(self, start, stop):
        self.calls.append((start, stop))
        if self.gate is not None:
            self.gate.wait(2)
        if self.error is not None:
            raise self.error
        return self.payload


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    real = compute_range
    monkeypatch.setattr(app_module, "compute_range", lambda preset: real(preset, today=TODAY))


async def settle(app, pilot) -> None:
    await app.workers.wait_for_complete()
    await pilot.pause()


@pytest.mark.asyncio
async def test_shell_loads_the_default_range():
    provider = FakeProvider()
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        assert app.current_preset == DEFAULT_PRESET
        assert provider.calls == [(date(2025, 5, 15), TODAY)]
        assert app.query_one("#view-overview", OverviewView).payload == PAYLOAD
        assert app.query_one("#loading").display is False
        assert app.query_one("#error").display is False


@pytest.mark.asyncio
async def test_default_provider_is_http():
    assert isinstance(GitAnalyticsApp(ENDPOINT).provider, HttpStatsProvider)


def test_load_tui_returns_the_app_entry_point():
    from git_analytics import main
    from git_analytics.tui.app import run_tui

    assert main.load_tui() is run_tui


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(120, 40), (160, 48), (240, 67)])
async def test_supported_sizes_show_the_dashboard(size):
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=size) as pilot:
        await settle(app, pilot)

        assert app.query_one("#too-small").display is False
        assert app.query_one("#body").display is True
        assert app.query_one("#header").display is True


@pytest.mark.asyncio
async def test_footer_shows_connection_type_and_uri():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    # 160 wide (not the 120 minimum): at minimum width the legend takes
    # 117/120 columns and the endpoint collapses to "…" (see the bounded
    # width test below) — full text is only expected where it fits.
    async with app.run_test(size=(160, 48)) as pilot:
        await settle(app, pilot)

        assert len(app.query("#endpoint")) == 0
        endpoint = app.query_one("#footer-endpoint")
        assert str(endpoint.content) == f"TCP {ENDPOINT.display()}"
        assert "right" in str(endpoint.styles.text_align)
        assert endpoint.region.x + endpoint.region.width == 160


@pytest.mark.asyncio
async def test_title_shows_the_repository_name():
    payload = dict(PAYLOAD, additional_data={"name_repo": "my-repo"})
    app = GitAnalyticsApp(ENDPOINT, FakeProvider(payload))

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        assert "my-repo" in str(app.query_one("#logo").content)


@pytest.mark.asyncio
async def test_title_is_plain_without_a_repository_name():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        assert str(app.query_one("#logo").content) == "Git Analytics"


@pytest.mark.asyncio
async def test_number_keys_switch_views_and_reuse_the_cached_payload():
    provider = FakeProvider()
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        await pilot.press("2")
        await pilot.pause()
        assert app.active_view == "authors"
        assert app.query_one("#views", ContentSwitcher).current == "view-authors"
        assert app.query_one("#sidebar", ListView).index == 1

        await pilot.press("3")
        await pilot.pause()
        assert app.active_view == "loc"
        assert app.query_one("#views", ContentSwitcher).current == "view-loc"

        assert len(provider.calls) == 1


@pytest.mark.asyncio
async def test_mnemonic_keys_switch_views():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        await pilot.press("C")
        await pilot.pause()
        assert app.active_view == "commits"


@pytest.mark.asyncio
async def test_range_change_fetches_once_and_then_uses_the_cache():
    provider = FakeProvider()
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        app.apply_preset(get_preset("days:7"))
        await settle(app, pilot)
        assert provider.calls[-1] == (date(2025, 6, 8), TODAY)

        app.apply_preset(get_preset("months:1"))
        await settle(app, pilot)
        assert len(provider.calls) == 2


@pytest.mark.asyncio
async def test_reload_clears_the_cache():
    provider = FakeProvider()
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)
        assert len(provider.calls) == 1

        await pilot.press("R")
        await settle(app, pilot)
        assert len(provider.calls) == 2


@pytest.mark.asyncio
async def test_provider_error_shows_the_error_pane():
    provider = FakeProvider(error=ProviderError("cannot reach http://127.0.0.1:8000: refused"))
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        assert app.query_one("#error").display is True
        assert app.query_one("#views").display is False
        message = str(app.query_one("#error-message").content)
        assert "cannot reach" in message


@pytest.mark.asyncio
async def test_stale_results_do_not_overwrite_the_current_view():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        app._store(("1999-01-01", "1999-12-31"), {"commits_summary": {"total_number_commit": 99}})
        assert app.query_one("#view-overview", OverviewView).payload == PAYLOAD

        app._show_error(("1999-01-01", "1999-12-31"), "old failure")
        assert app.query_one("#error").display is False


@pytest.mark.asyncio
async def test_unexpected_provider_exception_shows_the_error_pane():
    provider = FakeProvider(error=ValueError("boom"))
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        assert app.query_one("#error").display is True
        assert "unexpected error" in str(app.query_one("#error-message").content)


@pytest.mark.asyncio
async def test_loading_pane_is_visible_while_the_provider_blocks():
    provider = FakeProvider()
    provider.gate = threading.Event()
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        assert app.query_one("#loading").display is True
        assert app.query_one("#views").display is False

        provider.gate.set()
        await settle(app, pilot)
        assert app.query_one("#loading").display is False
        assert app.query_one("#views").display is True


@pytest.mark.asyncio
async def test_terminal_below_minimum_shows_the_warning():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot)

        assert app.query_one("#too-small").display is True
        assert app.query_one("#body").display is False
        assert app.query_one("#header").display is False
        assert app.query_one("#footer-row").display is False


@pytest.mark.asyncio
async def test_help_modal_opens_and_closes():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, HelpScreen)
        assert ENDPOINT.display() in str(app.screen.query_one("#help-footer").content)

        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, HelpScreen)


@pytest.mark.asyncio
async def test_sidebar_toggles():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        await pilot.press("s")
        await pilot.pause()
        assert app.query_one("#sidebar").display is False

        await pilot.press("s")
        await pilot.pause()
        assert app.query_one("#sidebar").display is True


class ChangingProvider:
    def __init__(self) -> None:
        self.calls = 0

    def fetch(self, start, stop):
        self.calls += 1
        name = "first-repo" if self.calls == 1 else "second-repo"
        return dict(PAYLOAD, additional_data={"name_repo": name})


@pytest.mark.asyncio
async def test_title_updates_when_the_range_changes():
    app = GitAnalyticsApp(ENDPOINT, ChangingProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)
        assert "first-repo" in str(app.query_one("#logo").content)

        app.apply_preset(get_preset("days:7"))
        await settle(app, pilot)
        assert "second-repo" in str(app.query_one("#logo").content)


@pytest.mark.asyncio
async def test_repository_name_is_escaped_not_markup():
    payload = dict(PAYLOAD, additional_data={"name_repo": "repo[red]evil"})
    app = GitAnalyticsApp(ENDPOINT, FakeProvider(payload))

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        assert "[red]evil" in str(app.query_one("#logo").render())


@pytest.mark.asyncio
async def test_footer_endpoint_width_is_bounded_at_minimum_size():
    long_endpoint = Endpoint("uds", path="/tmp/" + "x" * 80 + "/git-analytics.sock")
    app = GitAnalyticsApp(long_endpoint, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        endpoint = app.query_one("#footer-endpoint")
        assert endpoint.region.width <= 60
        # Post-layout re-crop (on_mount call_after_refresh): the label is
        # ellipsized against its allocated width (the legend leaves it
        # ~12 cells at minimum width), never a stale compose-time crop
        # whose ellipsis sits off-screen until the first resize.
        content = str(endpoint.content)
        assert content.endswith("…")
        assert len(content) <= endpoint.region.width


@pytest.mark.asyncio
async def test_error_message_with_brackets_renders_literally():
    provider = FakeProvider(error=ProviderError("failed [bad] path"))
    app = GitAnalyticsApp(ENDPOINT, provider)

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        assert app.query_one("#error").display is True
        assert "[bad]" in str(app.query_one("#error-message").render())


@pytest.mark.asyncio
async def test_footer_endpoint_with_brackets_renders_literally():
    endpoint = Endpoint("uds", path="/tmp/repo[red]evil.sock")
    app = GitAnalyticsApp(endpoint, FakeProvider())

    # 160 wide: at the 120 minimum the label collapses to "…" (legend wins).
    async with app.run_test(size=(160, 48)) as pilot:
        await settle(app, pilot)

        assert "[red]evil" in str(app.query_one("#footer-endpoint").render())


def test_range_expanded_is_false_before_mount():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    assert app._range_expanded() is False


@pytest.mark.asyncio
async def test_footer_legend_shows_digits_letters_and_keys():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await settle(app, pilot)

        legend = app.query_one("#footer-legend", Static)
        rendered = legend.render()
        plain = str(rendered)
        for token in (
            "? Help",
            "1 Overview",
            "2 Authors",
            "3 LOC",
            "4 Commits",
            "5 sTats",
            "r Range",
            "R Reload",
            "s/S Toggle/Focus sidebar",
            "q Quit",
            "^p Palette",
        ):
            assert token in plain
        # Help leads the legend; quit precedes the palette hint; palette
        # is lowercase "^p".
        assert plain.startswith("? Help")
        assert plain.index("q Quit") < plain.index("^p Palette")
        assert "^P" not in plain
        # No truncation splice (the stock Footer's overflow separator).
        assert "▏" not in plain

        # Static.render() returns a textual Content visual: plain text via
        # str(), styled ranges via its spans (rich Style or str). The
        # key-styled substrings, in order, are each view's digit + the
        # mnemonic letter highlighted inside its word, then the app keys.
        spans = getattr(rendered, "spans", None) or rendered._spans  # noqa: SLF001
        key_styled = [
            plain[span.start : span.end]
            for span in spans
            if "bold" in str(span.style) and ("#ffa62b" in str(span.style) or "255,166,43" in str(span.style))
        ]
<<<<<<< HEAD
        assert key_styled == ["?", "1", "O", "2", "A", "3", "L", "4", "C", "5", "T", "r", "R", "s/S", "q", "^p"]
=======
        assert key_styled == ["1", "O", "2", "A", "3", "L", "4", "C", "5", "T", "r", "R", "?", "s", "q", "^p"]
>>>>>>> 90ecd39 (test(tui): pin Stats in-word legend highlighting (5 STats))


@pytest.mark.asyncio
async def test_footer_legend_is_complete_at_minimum_size():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        legend = app.query_one("#footer-legend", Static)
        plain = str(legend.render())
        # Nothing dropped at the minimum size, even though the endpoint
        # label is squeezed to the remaining columns.
        assert "^p Palette" in plain
        assert "s/S Toggle/Focus sidebar" in plain
        assert "q Quit" in plain
        assert plain.index("? Help") == 0
        assert plain.index("q Quit") < plain.index("^p Palette")
        assert legend.region.width >= len(plain)

        endpoint = app.query_one("#footer-endpoint")
        assert endpoint.region.x + endpoint.region.width == 120


def test_footer_legend_highlights_letter_inside_word(monkeypatch):
    # The Stats case: binding letter past index 0, rendered uppercased
    # inside the word ("5" + "s" + bold "T" + "ats"). No live view on this
    # branch exercises index>0, so pin the path directly.
    monkeypatch.setattr(app_module, "VIEWS", (("stats", "Stats"),))
    monkeypatch.setattr(app_module, "_view_mnemonics", lambda: {"stats": ("5", "T")})

    text = app_module._footer_legend_text()

    assert text.plain.startswith("? Help 5 sTats")
    key_styled = [
        text.plain[span.start : span.end]
        for span in text.spans
        if "bold" in str(span.style) and ("#ffa62b" in str(span.style) or "255,166,43" in str(span.style))
    ]
    assert "T" in key_styled
    assert "S" not in key_styled


def test_footer_legend_falls_back_when_letter_absent_from_label(monkeypatch):
    monkeypatch.setattr(app_module, "VIEWS", (("weird", "Overview"),))
    monkeypatch.setattr(app_module, "_view_mnemonics", lambda: {"weird": ("9", "Z")})

    text = app_module._footer_legend_text()

    assert text.plain.startswith("? Help 9/Z Overview")


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(120, 40), (160, 48)])
async def test_range_dropdown_bottom_border_is_fully_rendered(size):
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=size) as pilot:
        await settle(app, pilot)

        await pilot.press("r")
        await pilot.pause()
        await pilot.pause()

        overlay = app.query_one("SelectOverlay")
        assert overlay.region.bottom <= size[1]

        strips = app.screen._compositor.render_strips()
        bottom_row = strips[overlay.region.y + overlay.region.height - 1].text
        assert "╰" in bottom_row
        assert "╯" in bottom_row

        screen_text = "\n".join(strip.text for strip in strips)
        for label in (
            "Last week",
            "Last 2 weeks",
            "Last month",
            "Last 3 months",
            "Last 6 months",
            "Last year",
            "All the time",
        ):
            assert label in screen_text


@pytest.mark.asyncio
async def test_stale_generation_results_are_dropped():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)
        key = app._key(app.current_range)
        generation = app._fetch_generation

        app._store(key, {"commits_summary": {"total_number_commit": 99}}, generation=generation - 1)
        assert app.query_one("#view-overview", OverviewView).payload == PAYLOAD

        app._main_focus_pending = True
        app._show_error(key, "superseded failure", generation=generation - 1)
        assert app._main_focus_pending is True
        assert app.query_one("#error").display is False


@pytest.mark.asyncio
async def test_keys_do_not_operate_the_hidden_ui_when_too_small():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot)

        await pilot.press("2")
        await pilot.pause()
        assert app.active_view == "overview"

        await pilot.press("r")
        await pilot.pause()
        assert app.query_one("#range").expanded is False

        sidebar_display = app.query_one("#sidebar").display
        await pilot.press("s")
        await pilot.pause()
        assert app.query_one("#sidebar").display == sidebar_display


@pytest.mark.asyncio
async def test_nav_keys_do_not_leak_past_the_closed_range_select():
    from textual.widgets import Select

    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await settle(app, pilot)

        select = app.query_one("#range", Select)
        select.focus()
        await pilot.pause()
        view = app.query_one("#view-overview", OverviewView)
        assert app.focused is select

        await pilot.press("j")
        await pilot.pause()
        assert view.scroll_y == 0
        assert app.focused is select
