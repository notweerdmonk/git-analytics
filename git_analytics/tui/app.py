"""Textual application shell: header, sidebar, view switcher, footer.

The app never runs analysis. It asks a :class:`StatsProvider` for the JSON
payload of the selected date range and hands that payload to the active view.
"""

from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from rich.markup import escape
from rich.style import Style
from rich.text import Text
from textual import events, work
from textual.actions import SkipAction
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import (
    ContentSwitcher,
    DataTable,
    Label,
    ListItem,
    ListView,
    OptionList,
    Select,
    Static,
)

from git_analytics.client import HttpStatsProvider, ProviderError
from git_analytics.endpoints import Endpoint
from git_analytics.ranges import (
    DEFAULT_PRESET,
    PRESETS,
    DateRange,
    RangePreset,
    compute_range,
    get_preset,
)
from git_analytics.tui.data import repo_name
from git_analytics.tui.providers import StatsProvider
from git_analytics.tui.views import AuthorsView, BaseView, CommitsView, LocView, OverviewView, StatsView
from git_analytics.tui.widgets import ErrorPane, LoadingPane, TooSmall

MIN_WIDTH = 120
MIN_HEIGHT = 40

# (key, label) in web order; the index is also the 1-5 shortcut.
VIEWS: Tuple[Tuple[str, str], ...] = (
    ("overview", "Overview"),
    ("authors", "Authors"),
    ("loc", "Lines of code"),
    ("commits", "Commits"),
    ("stats", "Stats"),
)

# Custom footer legend (Q22) replaces textual's stock Footer widget, which
# truncated its item list at supported widths (the endpoint label claimed
# half the row) and spliced the "^P Palette" hint against "Reload" with no
# gap. Key color is textual-dark's $footer-key-foreground, resolved on a
# FooterKey child as bold #ffa62b; the app never switches themes, so the hex
# is pinned here (IMPLEMENTATION_PLAN §17.2). Descriptions use a muted gray
# (#adb5bd) close to the stock footer's description tone.
_FOOTER_KEY_STYLE = Style(color="#ffa62b", bold=True)
_FOOTER_DESC_STYLE = Style(color="#adb5bd")

# Help item, rendered first in the legend (Q24: discoverability first,
# stays visible when narrow terminals squeeze the row).
_FOOTER_HELP_ITEM: Tuple[str, str] = ("?", "Help")

# Non-view legend items: (key display, label). "s/S" covers both sidebar
# keys in one item — lowercase s toggles, uppercase S focuses (Q24).
# "^p" is textual's default command-palette binding (the stock Footer
# rendered it as "^P"; the legend shows it lowercase, as typed). The
# hint stays (hand-rendered now that the stock Footer, which used to
# supply it, is gone — the binding itself is unchanged). Quit precedes
# the palette hint.
_FOOTER_EXTRA_ITEMS: Tuple[Tuple[str, str], ...] = (
    ("r", "Range"),
    ("R", "Reload"),
    ("s/S", "Toggle/Focus sidebar"),
    ("q", "Quit"),
    ("^p", "Palette"),
)

# Legend-only label abbreviations: "Lines of code" would push the legend
# past the 120-column minimum once the Stats item joins at the Branch-1
# rebase (128 cells measured); the sidebar/help keep the full name.
_FOOTER_LABEL_OVERRIDES = {"loc": "LOC"}


def _view_mnemonics() -> Dict[str, Tuple[str, str]]:
    """Map each view key to its ``(digit, letter)`` shortcut pair.

    Derived from the ``show_view`` bindings themselves, so the legend can
    never drift from the keys that actually work — in particular the Stats
    view's letter is ``T`` (its binding), not ``S`` (its key initial, taken
    by the sidebar toggle).
    """
    found: Dict[str, Dict[str, str]] = {}
    for entry in GitAnalyticsApp.BINDINGS:  # resolved at call time (compose)
        # BINDINGS entries may be plain (key, action[, description]) tuples.
        binding = entry if isinstance(entry, Binding) else Binding(*entry)
        if not binding.action.startswith("show_view("):
            continue
        view_key = binding.action.split("'")[1]
        kind = "digit" if binding.key.isdigit() else "letter"
        found.setdefault(view_key, {})[kind] = binding.key
    return {key: (parts.get("digit", ""), parts.get("letter", "")) for key, parts in found.items()}


def _footer_legend_text() -> Text:
    """One-line footer legend: help first, then digit + highlighted letter.

    Order: ``? Help``, view items (digit key token + label with the
    binding's letter highlighted in place), then range/reload/sidebar/
    quit/palette items. The highlighted letter is located
    case-insensitively in the label and shown uppercased as bound
    (``1 **O**verview``); any prefix before it renders lowercased, so
    Stats reads ``5 s**T**ats`` — a capital ``S`` there would collide
    visually with the ``S`` focus-sidebar key. If a future view's
    letter does not occur in its label, fall back to the explicit
    ``{digit}/{letter}`` token. Items are separated by a single space
    (styled key tokens keep them distinct; two-space gaps overflowed
    the 120-column minimum once the ``s/S`` item joined — Q24).
    """
    mnemonics = _view_mnemonics()
    legend = Text()

    def gap() -> None:
        if len(legend):
            legend.append(" ")

    def plain_item(keys: str, label: str) -> None:
        gap()
        legend.append(keys, style=_FOOTER_KEY_STYLE)
        legend.append(f" {label}", style=_FOOTER_DESC_STYLE)

    plain_item(*_FOOTER_HELP_ITEM)
    for key, label in VIEWS:
        gap()
        digit, letter = mnemonics.get(key, ("", ""))
        label = _FOOTER_LABEL_OVERRIDES.get(key, label)
        index = label.lower().find(letter.lower()) if letter else -1
        if letter and index >= 0:
            legend.append(digit, style=_FOOTER_KEY_STYLE)
            legend.append(" ")
            # Lowercase only the first character of the prefix (Stats ->
            # s**T**ats): a capital S there would collide visually with
            # the S focus-sidebar key; later prefix chars keep their case.
            prefix = label[:index]
            if prefix:
                prefix = prefix[0].lower() + prefix[1:]
            legend.append(prefix, style=_FOOTER_DESC_STYLE)
            # Uppercase as bound: Stats renders s**T**ats, not s**t**ats.
            legend.append(label[index].upper(), style=_FOOTER_KEY_STYLE)
            legend.append(label[index + 1 :], style=_FOOTER_DESC_STYLE)
        else:
            token = f"{digit}/{letter}" if letter else digit
            legend.append(token, style=_FOOTER_KEY_STYLE)
            legend.append(f" {label}", style=_FOOTER_DESC_STYLE)
    for keys, label in _FOOTER_EXTRA_ITEMS:
        plain_item(keys, label)
    return legend

HELP_TEXT = """\
Views
  1 / O  Overview
  2 / A  Authors
  3 / L  Lines of code
  4 / C  Commits
  5 / T  Stats

Navigation
  j k, arrows      move in the sidebar, menus, tables, and dropdowns
  ctrl+d / ctrl+u  page down / up in the focused widget
  shift+j / shift+k, pgdn / pgup  scroll the current pane
  tab / shift+tab  cycle panes (sidebar / content)
  space / l        next item in the current pane
  ctrl+space / h   previous item in the current pane

Keys
  r      focus the date range and open its menu
  R      clear the cache and reload
  s      show or hide the sidebar
  S      show (if hidden) and focus the sidebar
  ?      this help
  q      quit (ctrl+c also quits)

Ranges
  Last week, Last 2 weeks, Last month, Last 3 months,
  Last 6 months, Last year, All the time.
"""

# App actions suspended while the range dropdown is open (see check_action).
_MENU_GATED_ACTIONS = frozenset(
    {
        "quit", "show_view", "focus_range", "reload", "help",
        "toggle_sidebar", "focus_sidebar", "cycle_pane", "focus_in_pane",
        "scroll_pane_down", "scroll_pane_up", "scroll_pane_page_down", "scroll_pane_page_up",
    }
)

# Vim-style keys mapped to the Textual actions the arrow/page keys trigger.
# The first candidate that exists (and does not raise SkipAction) wins, so
# cursor widgets use cursor_* and scrollables fall back to scroll_*.
# Pane-scroll keys (shift+j/k, pgdn/pgup) act on the pane containing
# focus: the sidebar pages its list (only visibly if it ever overflows;
# with five items at supported sizes it never does — the branch is kept
# for symmetry and stays a no-op), the content pane scrolls the view.
PANE_SCROLL_ACTIONS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "J": {"sidebar": ("page_down",), "content": ("scroll_down",)},
    "K": {"sidebar": ("page_up",), "content": ("scroll_up",)},
    "pagedown": {"sidebar": ("page_down",), "content": ("page_down",)},
    "pageup": {"sidebar": ("page_up",), "content": ("page_up",)},
}

NAV_ACTIONS: Dict[str, Tuple[str, ...]] = {
    "j": ("cursor_down", "scroll_down"),
    "k": ("cursor_up", "scroll_up"),
    "ctrl+d": ("page_down",),
    "ctrl+u": ("page_up",),
}


class HelpScreen(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "dismiss", "Close"),
        Binding("?", "dismiss", "Close"),
        Binding("q", "dismiss", "Close", show=False),
    ]

    def __init__(self, endpoint: Endpoint) -> None:
        super().__init__()
        self.endpoint = endpoint

    def compose(self) -> ComposeResult:
        with Vertical(id="help"):
            yield Static(HELP_TEXT, id="help-text")
            yield Static(f"Endpoint: {escape(self.endpoint.display())}    esc to close", id="help-footer")

    async def action_dismiss(self, result: None = None) -> None:
        self.dismiss()


class GitAnalyticsApp(App[None]):
    CSS_PATH = "app.tcss"
    TITLE = "Git Analytics"

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("ctrl+c", "quit", "Quit", show=False),
        Binding("1", "show_view('overview')", "Overview"),
        Binding("O", "show_view('overview')", "Overview", show=False),
        Binding("2", "show_view('authors')", "Authors"),
        Binding("A", "show_view('authors')", "Authors", show=False),
        Binding("3", "show_view('loc')", "Lines of code"),
        Binding("L", "show_view('loc')", "Lines of code", show=False),
        Binding("4", "show_view('commits')", "Commits"),
        Binding("C", "show_view('commits')", "Commits", show=False),
        Binding("5", "show_view('stats')", "Stats"),
        Binding("T", "show_view('stats')", "Stats", show=False),
        Binding("r", "focus_range", "Range"),
        Binding("R", "reload", "Reload"),
        Binding("?", "help", "Help"),
        Binding("s", "toggle_sidebar", "Sidebar"),
        Binding("S", "focus_sidebar", "Sidebar", show=False),
        Binding("j", "nav_down", "", priority=True, show=False),
        Binding("k", "nav_up", "", priority=True, show=False),
        Binding("ctrl+d", "nav_page_down", "", priority=True, show=False),
        Binding("ctrl+u", "nav_page_up", "", priority=True, show=False),
        Binding("h", "focus_in_pane(-1)", "", priority=True, show=False),
        Binding("l", "focus_in_pane(1)", "", priority=True, show=False),
        Binding("space", "focus_in_pane(1)", "", priority=True, show=False),
        Binding("ctrl+space", "focus_in_pane(-1)", "", priority=True, show=False),
        Binding("J", "scroll_pane_down", "", priority=True, show=False),
        Binding("K", "scroll_pane_up", "", priority=True, show=False),
        Binding("pagedown", "scroll_pane_page_down", "", priority=True, show=False),
        Binding("pageup", "scroll_pane_page_up", "", priority=True, show=False),
        Binding("tab", "cycle_pane(1)", "Next pane", priority=True, show=False),
        Binding("shift+tab", "cycle_pane(-1)", "Previous pane", priority=True, show=False),
    ]

    def __init__(self, endpoint: Endpoint, provider: Optional[StatsProvider] = None) -> None:
        super().__init__()
        self.endpoint = endpoint
        self.provider: StatsProvider = provider if provider is not None else HttpStatsProvider(endpoint)
        self.current_preset: RangePreset = DEFAULT_PRESET
        self.current_range: DateRange = compute_range(DEFAULT_PRESET)
        self.active_view = "overview"
        self.payloads: Dict[Tuple[Optional[str], Optional[str]], Dict[str, Any]] = {}
        self._main_focus_pending = False
        self._startup_focus_pending = True
        # Bumped on every load in _render_or_load (main thread); fetch
        # workers capture their generation and stale completions are
        # dropped in _store/_show_error. Thread workers cannot be
        # cancelled, so without this an R-reload's superseded fetch
        # finishing last would overwrite the fresher payload.
        self._fetch_generation = 0
        self._too_small = False

    def compose(self) -> ComposeResult:
        with Horizontal(id="header"):
            yield Static("Git Analytics", id="logo")
            yield Select(
                [(preset.label, preset.key) for preset in PRESETS],
                value=DEFAULT_PRESET.key,
                allow_blank=False,
                # The overlay's type-to-search would swallow h/j/k/l before
                # the app sees them; vim navigation matters more here.
                type_to_search=False,
                id="range",
            )
        with Horizontal(id="body"):
            yield ListView(
                *[ListItem(Label(f"{index + 1}  {label}"), id=f"nav-{key}") for index, (key, label) in enumerate(VIEWS)],
                id="sidebar",
            )
            with Vertical(id="content"):
                yield LoadingPane(id="loading")
                yield ErrorPane(id="error")
                yield ContentSwitcher(
                    OverviewView(id="view-overview"),
                    AuthorsView(id="view-authors"),
                    LocView(id="view-loc"),
                    CommitsView(id="view-commits"),
                    StatsView(id="view-stats"),
                    initial="view-overview",
                    id="views",
                )
        with Horizontal(id="footer-row"):
            yield Static(_footer_legend_text(), id="footer-legend")
            yield Static(self._footer_endpoint_text(), id="footer-endpoint")
        yield TooSmall(id="too-small")

    def on_mount(self) -> None:
        self.query_one("#sidebar", ListView).index = 0
        self.watch(self.query_one("#range", Select), "expanded", self._on_range_expanded_changed, init=False)
        # The endpoint label was composed before layout (width unknown, so
        # the half-screen fallback budget was baked in); re-crop it against
        # its real allocated width once the first refresh settles.
        self.call_after_refresh(
            lambda: self.query_one("#footer-endpoint", Static).update(self._footer_endpoint_text())
        )
        self._render_or_load()

    def _on_range_expanded_changed(self, old: bool, new: bool) -> None:
        """Menu closed by a pick or escape: request main-pane focus.

        At watcher time focus is still on the overlay for both cases, and
        the Select refocuses itself right after, so focusing immediately
        would lose. Instead set a pending flag: `_apply_pending_focus`
        (after refresh, refocus settled) moves focus when the views are
        displayed, and `_show_payload` consumes the flag when a fetch was
        in flight (hiding the views clears focus to None meanwhile). A
        tab-away blur dismiss lands here with focus already on the
        destination widget and is ignored.
        """
        if old and not new and isinstance(self.focused, OptionList):
            self._main_focus_pending = True
            self.call_after_refresh(self._apply_pending_focus)

    def _apply_pending_focus(self) -> None:
        if not self._main_focus_pending:
            return
        if self._is_too_small():
            return
        if self.query_one("#views").display in (False, "none"):
            # Loading: keep the flag for _show_payload. Error screen: no
            # payload is coming, so drop it instead of leaking it.
            if self.query_one("#error").display not in (False, "none"):
                self._main_focus_pending = False
            return
        self._main_focus_pending = False
        self._focus_main_pane()

    def on_resize(self, event: events.Resize) -> None:
        self.query_one("#footer-endpoint", Static).update(self._footer_endpoint_text())
        too_small = event.size.width < MIN_WIDTH or event.size.height < MIN_HEIGHT
        was_too_small = self._too_small
        self._too_small = too_small
        for selector in ("#header", "#body", "#footer-row"):
            for widget in self.query(selector):
                widget.display = not too_small
        for widget in self.query("#too-small"):
            widget.display = too_small
        if was_too_small and not too_small and self.focused is None:
            # Restored from the too-small warning with focus nowhere:
            # land in the main pane once the relayout settles.
            self.call_after_refresh(self._refocus_if_lost)

    # ---- events ---------------------------------------------------------

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id != "range" or event.value is Select.BLANK:
            return
        if str(event.value) == self.current_preset.key:
            return
        self.apply_preset(get_preset(str(event.value)))

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "sidebar":
            return
        self.action_show_view(VIEWS[event.index][0])

    def _nav(self, key: str) -> bool:
        """Run one vim-nav key against the right target; True if handled."""
        if isinstance(self.screen, HelpScreen):
            return False
        target = self._nav_target()
        if target is not None:
            return self._dispatch_nav(target, key)
        if self._focus_on_range():
            # Closed range Select only: the open overlay is an OptionList
            # target above. Leaking to the view would scroll it behind
            # the header chooser (space/l/h already SkipAction here).
            return False
        if key in ("j", "k", "ctrl+d", "ctrl+u"):
            view = self.query_one(f"#view-{self.active_view}", BaseView)
            return self._dispatch_nav(view, key)
        return False

    def action_nav_down(self) -> None:
        if not self._nav("j"):
            raise SkipAction

    def action_nav_up(self) -> None:
        if not self._nav("k"):
            raise SkipAction

    def action_scroll_pane_down(self) -> None:
        if not self._scroll_pane("J"):
            raise SkipAction

    def action_scroll_pane_up(self) -> None:
        if not self._scroll_pane("K"):
            raise SkipAction

    def action_scroll_pane_page_down(self) -> None:
        if not self._scroll_pane("pagedown"):
            raise SkipAction

    def action_scroll_pane_page_up(self) -> None:
        if not self._scroll_pane("pageup"):
            raise SkipAction

    def _scroll_pane(self, key: str) -> bool:
        """Scroll/page the pane containing focus (see PANE_SCROLL_ACTIONS)."""
        if isinstance(self.screen, HelpScreen):
            return False
        focused = self.focused
        if focused is None:
            return False
        sidebar = self.query_one("#sidebar", ListView)
        if focused is sidebar or sidebar in focused.ancestors:
            return self._run_actions(sidebar, PANE_SCROLL_ACTIONS[key]["sidebar"])
        content = self.query_one("#content", Vertical)
        if focused is content or content in focused.ancestors:
            view = self.query_one(f"#view-{self.active_view}", BaseView)
            return self._run_actions(view, PANE_SCROLL_ACTIONS[key]["content"])
        return False

    def action_nav_page_down(self) -> None:
        if not self._nav("ctrl+d"):
            raise SkipAction

    def action_nav_page_up(self) -> None:
        if not self._nav("ctrl+u"):
            raise SkipAction

    def _nav_target(self) -> Optional[Any]:
        # Note: the open dropdown's SelectOverlay subclasses OptionList, so
        # the isinstance check already catches it when it has focus.
        focused = self.focused
        if isinstance(focused, (ListView, DataTable, OptionList)):
            return focused
        return None

    def _dispatch_nav(self, target: Any, key: str) -> bool:
        return self._run_actions(target, NAV_ACTIONS.get(key, ()))

    def _run_actions(self, target: Any, actions: Tuple[str, ...]) -> bool:
        # Direct calls (not run_action): every current target's actions are
        # synchronous. If a future target had an async action, switch to
        # run_action and await it here.
        for action in actions:
            method = getattr(target, f"action_{action}", None)
            if method is None:
                continue
            try:
                method()
            except SkipAction:
                continue
            return True
        return False

    # ---- actions --------------------------------------------------------

    def action_show_view(self, name: str) -> None:
        keys = [key for key, _ in VIEWS]
        if name not in keys:
            return
        previous = self.query_one(f"#view-{self.active_view}", BaseView)
        focused = self.focused
        changed = name != self.active_view
        self.active_view = name
        self.query_one("#views", ContentSwitcher).current = f"view-{name}"
        self.query_one("#sidebar", ListView).index = keys.index(name)
        self._render_or_load()
        if changed and focused is not None and (focused is previous or previous in focused.ancestors):
            # Focus was inside the outgoing view, which is now hidden:
            # Textual clears it to None once the hide lands, so refocus
            # the new main pane after the switch settles.
            self.call_after_refresh(self._focus_main_pane)

    def action_focus_range(self) -> None:
        select = self.query_one("#range", Select)
        select.focus()
        select.action_show_overlay()

    def action_focus_sidebar(self) -> None:
        if self.size.width < MIN_WIDTH or self.size.height < MIN_HEIGHT:
            return
        sidebar = self.query_one("#sidebar", ListView)
        sidebar.display = True
        sidebar.focus()

    def _range_expanded(self) -> bool:
        try:
            matches = self.query("#range")
        except Exception:  # noqa: BLE001 - no screen stack yet / after teardown
            return False
        return bool(matches) and matches.first(Select).expanded

    def _is_too_small(self) -> bool:
        return self._too_small or self.size.width < MIN_WIDTH or self.size.height < MIN_HEIGHT

    def check_action(self, action: str, parameters: Tuple[Any, ...]) -> Optional[bool]:
        """Disable app actions while the range dropdown is open.

        With type-to-search off, letter keys reach app bindings even with
        the menu expanded (`q` would quit, `A` switch views behind it).
        Navigation actions (`nav_*`) stay enabled; Tab falls through to
        the Screen default, blur-dismissing the menu, and PgDn/PgUp fall
        through to the overlay's own paging (like ctrl+d/ctrl+u) while
        J/K are inert there.

        Below the minimum size the real UI is hidden behind the warning,
        so every action except quit is disabled too: keys must not switch
        views, toggle the hidden sidebar, or open the range menu over it.
        """
        if action not in ("quit", "dismiss") and self._is_too_small():
            return False
        if action in _MENU_GATED_ACTIONS and self._range_expanded():
            return False
        return True

    def action_cycle_pane(self, direction: int = 1) -> None:
        """Cycle focus between panes (sidebar/content), skipping hidden ones.

        The range chooser in the header is deliberately not a pane; it is
        reachable with `r`. From outside both panes, forward goes to the
        first pane and backward to the last.
        """
        if isinstance(self.screen, HelpScreen):
            raise SkipAction
        if self.size.width < MIN_WIDTH or self.size.height < MIN_HEIGHT:
            return
        try:
            sidebar = self.query_one("#sidebar", ListView)
            content = self.query_one("#content", Vertical)
            views = self.query_one("#views", ContentSwitcher)
        except Exception:  # noqa: BLE001 - invoked before mount
            return

        panes: List[Any] = [sidebar]
        if views.display not in (False, "none"):
            panes.append(content)
        visible = [pane for pane in panes if pane.display not in (False, "none")]
        if not visible:
            return

        focused = self.focused
        current = -1
        for index, pane in enumerate(visible):
            if focused is pane or (focused is not None and pane in focused.ancestors):
                current = index
                break

        if current == -1:
            target = visible[0] if direction >= 0 else visible[-1]
        else:
            target = visible[(current + direction) % len(visible)]

        if target is sidebar:
            sidebar.focus()
            return

        self._focus_main_pane()

    def _focus_main_pane(self) -> None:
        """Focus the active view itself (its top).

        Landing on the first focusable descendant instead would scroll
        the view to that widget (e.g. a collapsible title far below the
        fold); from the root, Space/l cycle into the widgets.
        """
        self.query_one(f"#view-{self.active_view}", BaseView).focus()

    def _focus_on_range(self) -> bool:
        """True when focus sits on the range chooser or its open overlay."""
        focused = self.focused
        if focused is None:
            return False
        if isinstance(focused, OptionList):
            return True
        matches = self.query("#range")
        return bool(matches) and focused is matches.first(Select)

    def action_focus_in_pane(self, direction: int = 1) -> None:
        """Cycle focusable items within the current pane.

        Panes are the sidebar and the content area (the same pair Tab
        cycles). Focus in the header (range chooser) is in no pane, so the
        action raises SkipAction and the key falls through (e.g. the `l`
        mnemonic, or space opening the closed Select).
        """
        focused = self.focused
        if focused is None or isinstance(self.screen, HelpScreen):
            raise SkipAction

        panes = [self.query_one("#sidebar", ListView), self.query_one("#content", Vertical)]
        pane = next(
            (candidate for candidate in panes if focused is candidate or candidate in focused.ancestors),
            None,
        )
        if pane is None:
            raise SkipAction

        items: List[Any] = []
        if pane.can_focus and pane.region.width > 0:
            items.append(pane)
        items.extend(w for w in pane.query("*") if w.can_focus and w.region.width > 0)

        # The active view root is a focus stop with no visible highlight
        # (the "void" before the first / after the last real element).
        # Skip it as a target when highlighted alternatives exist, but step
        # from it by DOM position when it currently holds focus.
        view = self.query_one(f"#view-{self.active_view}", BaseView) if pane.id == "content" else None
        targets = [w for w in items if w is not view] or items
        if focused in targets:
            targets[(targets.index(focused) + direction) % len(targets)].focus()
        elif focused in items:
            index = items.index(focused)
            if direction > 0:
                target = next((w for w in items[index + 1:] if w in targets), targets[0])
            else:
                target = next((w for w in reversed(items[:index]) if w in targets), targets[-1])
            target.focus()
        # Otherwise the focused widget has no laid-out region yet (stale
        # layout right after a switch): swallow the key.

    def action_reload(self) -> None:
        self.payloads.clear()
        self._render_or_load()

    def action_toggle_sidebar(self) -> None:
        sidebar = self.query_one("#sidebar", ListView)
        sidebar.display = not sidebar.display

    def action_help(self) -> None:
        self.push_screen(HelpScreen(self.endpoint))

    def apply_preset(self, preset: RangePreset) -> None:
        self.current_preset = preset
        self.current_range = compute_range(preset)
        self._render_or_load()

    # ---- data flow ------------------------------------------------------

    def _key(self, date_range: DateRange) -> Tuple[Optional[str], Optional[str]]:
        start = date_range.start.isoformat() if date_range.start is not None else None
        stop = date_range.stop.isoformat() if date_range.stop is not None else None
        return start, stop

    def _render_or_load(self) -> None:
        key = self._key(self.current_range)
        payload = self.payloads.get(key)
        if payload is None:
            self._fetch_generation += 1
            self._show_loading()
            self._fetch(self.current_range.start, self.current_range.stop, key, self._fetch_generation)
        else:
            self._show_payload(payload)

    @work(thread=True, exclusive=True, group="stats")
    def _fetch(
        self,
        start: Optional[date],
        stop: Optional[date],
        key: Tuple[Optional[str], Optional[str]],
        generation: Optional[int] = None,
    ) -> None:
        try:
            payload = self.provider.fetch(start, stop)
        except ProviderError as exc:
            self.call_from_thread(self._show_error, key, str(exc), generation)
        except Exception as exc:  # noqa: BLE001 - never leave the user on a blank screen
            self.call_from_thread(self._show_error, key, f"unexpected error: {exc!r}", generation)
        else:
            self.call_from_thread(self._store, key, payload, generation)

    def _is_stale_fetch(self, generation: Optional[int]) -> bool:
        return generation is not None and generation != self._fetch_generation

    def _store(
        self,
        key: Tuple[Optional[str], Optional[str]],
        payload: Dict[str, Any],
        generation: Optional[int] = None,
    ) -> None:
        if self._is_stale_fetch(generation):
            return
        self.payloads[key] = payload
        if key == self._key(self.current_range):
            self._show_payload(payload)

    def _footer_endpoint_text(self) -> str:
        text = f"{self.endpoint.kind.upper()} {self.endpoint.display()}"
        # The label shares the row with the (shrink-to-fit) footer legend;
        # crop against the label's own allocated width (size.width already
        # excludes padding), ellipsizing long socket paths instead of
        # wrapping out of the row. Before mount the width is unknown — fall
        # back to half the screen; on_mount re-crops after layout. A laid-out
        # label squeezed to zero content cells (region wide enough for
        # padding only) collapses to a bare ellipsis, as does a 1-cell slot.
        try:
            endpoint = self.query_one("#footer-endpoint", Static)
            width = endpoint.size.width
            laid_out = endpoint.region.width > 0
        except Exception:  # noqa: BLE001 - invoked before mount
            width, laid_out = 0, False
        available = width if laid_out else max(self.size.width // 2, 8)
        if available <= 1:
            return "…"
        if len(text) > available:
            text = text[: available - 1] + "…"
        return escape(text)

    def _show_payload(self, payload: Dict[str, Any]) -> None:
        name = repo_name(payload)
        self.query_one("#logo", Static).update(f"Git Analytics · {escape(name)}" if name else "Git Analytics")
        self.query_one("#loading").display = False
        self.query_one("#error").display = False
        self.query_one("#views").display = True
        view = self.query_one(f"#view-{self.active_view}", BaseView)
        if view.payload is not payload:
            # Re-showing the identical payload (e.g. reselecting the active
            # view) must not rebuild it: Authors would lose the expanded
            # accordion entry and table cursor, and focus inside a pruned
            # collapsible could strand at None.
            previous_payload = view.payload
            try:
                view.render_payload(payload, self.current_preset.label)
            except Exception:
                # Views set self.payload as their first line; restore it so
                # a later show of this payload retries instead of being
                # identity-skipped forever.
                view.payload = previous_payload
                raise
        # In the help modal app.focused is None (nothing focusable there);
        # moving focus underneath it would steal the restored focus on
        # dismiss, so payload-driven refocuses wait for the main screen.
        # The pending flags are consumed only when that refocus actually
        # runs; under the modal they stay set for the next payload show.
        if not isinstance(self.screen, HelpScreen):
            if self.focused is None or (
                (self._startup_focus_pending or self._main_focus_pending) and self._focus_on_range()
            ):
                self._focus_main_pane()
            self._startup_focus_pending = False
            self._main_focus_pending = False
        # Hiding the outgoing view clears focus only once the display
        # change is processed (after this method), so re-check lost focus
        # on the next refresh and land in the shown pane.
        self.call_after_refresh(self._refocus_if_lost)

    def _refocus_if_lost(self) -> None:
        if isinstance(self.screen, HelpScreen) or self._is_too_small():
            return
        if self.focused is None and self.query_one("#views").display not in (False, "none"):
            self._focus_main_pane()

    def _show_loading(self) -> None:
        self.query_one("#error").display = False
        self.query_one("#views").display = False
        self.query_one("#loading").display = True

    def _show_error(
        self,
        key: Tuple[Optional[str], Optional[str]],
        message: str,
        generation: Optional[int] = None,
    ) -> None:
        # Stale checks come before any pending-flag clearing: a superseded
        # fetch's error must not consume the new range's pending focus.
        if self._is_stale_fetch(generation):
            return
        if key != self._key(self.current_range):
            return
        self._main_focus_pending = False
        self._startup_focus_pending = False
        self.query_one("#loading").display = False
        self.query_one("#views").display = False
        self.query_one("#error", ErrorPane).show(message)
        self.query_one("#error").display = True


def run_tui(endpoint: Endpoint, provider: Optional[StatsProvider] = None) -> None:
    GitAnalyticsApp(endpoint, provider).run()
