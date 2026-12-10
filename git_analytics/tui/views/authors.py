"""Authors view: churn bars, braille donuts, per-author accordion, table."""

import asyncio
from typing import Any, Dict, List, Optional

from rich.markup import escape
from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Collapsible, DataTable, Static

from git_analytics.tui.data import (
    COMMIT_TYPE_COLORS,
    DELETIONS_COLOR,
    INSERTIONS_COLOR,
    author_colors,
    author_commit_types,
    author_extensions,
    author_hours,
    authors,
    legend_markup,
)
from git_analytics.tui.views.base import BaseView
from git_analytics.tui.widgets import BarChart, BrailleDonut, Card

EXTENSIONS_TOOLTIP = "Churn per file extension for this author."
TYPES_TOOLTIP = "Commits by conventional-commit type for this author."
HOURS_TOOLTIP = "Commits by hour of day for this author."

# Above this many authors the accordion bodies are built lazily on first
# expand instead of eagerly at render time. Measured eager cost at 240x67:
# ~90 ms/author (50 authors ~3 s, 300 ~28 s to first paint); shells mount
# in well under a second at any count.
LAZY_ACCORDION_THRESHOLD = 25


class AuthorsView(BaseView):
    VIEW_TITLE = "Authors"

    def compose(self) -> ComposeResult:
        yield Static(self.VIEW_TITLE, classes="view-title")
        yield Card(
            "Lines insertions & deletions per author",
            Vertical(
                BarChart(id="ins-del-chart"),
                Static(id="ins-del-legend", classes="chart-legend"),
                id="ins-del-body",
            ),
            id="ins-del-card",
        )
        with Horizontal(id="donut-row"):
            yield Card(
                "Code churn by author",
                Vertical(
                    BrailleDonut(id="churn-donut"),
                    Static(id="churn-legend", classes="chart-legend"),
                    id="churn-body",
                ),
                id="churn-card",
            )
            yield Card(
                "Commit totals by author",
                Vertical(
                    BrailleDonut(id="totals-donut"),
                    Static(id="totals-legend", classes="chart-legend"),
                    id="totals-body",
                ),
                id="totals-card",
            )
        yield Card("More by authors", Vertical(id="authors-accordion"), id="accordion-card")
        yield Card("Author contributions", DataTable(id="contributions-table"), id="contributions-card")

    def on_mount(self) -> None:
        table = self.query_one("#contributions-table", DataTable)
        table.add_columns("Author", "Commits", "Insertions", "Deletions")

    def render_payload(self, payload: Dict[str, Any], range_label: str = "") -> None:
        self.payload = payload
        # Defer until the widgets have a size so the donuts are not 8x4.
        self.call_after_refresh(self._render_all, payload)

    def _render_all(self, payload: Dict[str, Any]) -> None:
        stats = authors(payload)
        names = list(stats)
        colors = author_colors(names)

        self._render_lines(names, stats)
        self._render_donuts(names, stats, colors)
        self._fill_accordion(payload, names, colors)
        self._fill_table(names, stats)

    def _render_lines(self, names: List[str], stats: Dict[str, Dict[str, int]]) -> None:
        insertions = [stats[name]["insertions"] for name in names]
        deletions = [-stats[name]["deletions"] for name in names]
        self.query_one("#ins-del-chart", BarChart).render_series(
            names,
            [insertions, deletions],
            [INSERTIONS_COLOR, DELETIONS_COLOR],
            stacked=False,
            ylabel="lines",
        )
        self.query_one("#ins-del-legend", Static).update(
            f"[{INSERTIONS_COLOR}]■[/] Insertions   [{DELETIONS_COLOR}]■[/] Deletions"
        )

    def _render_donuts(
        self, names: List[str], stats: Dict[str, Dict[str, int]], colors: Dict[str, str]
    ) -> None:
        churn = [stats[name]["insertions"] + stats[name]["deletions"] for name in names]
        commits = [stats[name]["commits"] for name in names]
        palette = [colors[name] for name in names]

        self.query_one("#churn-donut", BrailleDonut).render_values(churn, palette)
        self.query_one("#churn-legend", Static).update(legend_markup(names, churn, colors))
        self.query_one("#totals-donut", BrailleDonut).render_values(commits, palette, inner_ratio=0)
        self.query_one("#totals-legend", Static).update(legend_markup(names, commits, colors))

    @work(exclusive=True, group="authors-accordion")
    async def _fill_accordion(self, payload: Dict[str, Any], names: List[str], colors: Dict[str, str]) -> None:
        lazy = len(names) > LAZY_ACCORDION_THRESHOLD
        container = self.query_one("#authors-accordion", Vertical)
        # Await the prune: mounting before it completes reuses the author-N
        # ids that are still registered and raises DuplicateIds. Shielded so
        # cancelling this exclusive worker mid-prune cannot abort the prune
        # gather's deregistration cleanup; a cancelled worker never reaches
        # mount_all, and the superseding worker re-prunes before mounting.
        await asyncio.shield(container.remove_children())
        await container.mount_all(
            [self._author_collapsible(payload, index, name, colors, lazy) for index, name in enumerate(names)]
        )
        if not lazy:
            self.call_after_refresh(self._refresh_author_donuts, payload, names)

    async def on_collapsible_expanded(self, event: Collapsible.Expanded) -> None:
        """Build a lazy accordion body on first expand.

        The (payload, name, color) stamp travels on the placeholder widget
        itself, so an expand landing mid-rebuild can never pair the new
        author map with a not-yet-pruned shell, nor build a stale shell
        from a superseded payload.
        """
        collapsible = event.collapsible
        if collapsible.id is None or not collapsible.id.startswith("author-"):
            return
        index = int(collapsible.id.rsplit("-", 1)[1])
        placeholders = collapsible.query(f"#author-body-{index}")
        if not placeholders:
            return
        body = placeholders.first(Vertical)
        stamp = getattr(body, "lazy_author", None)
        if not isinstance(stamp, tuple) or len(stamp) != 3 or body.children:
            return
        if getattr(body, "lazy_building", False):
            return
        payload, name, color = stamp
        body.lazy_building = True  # type: ignore[attr-defined]
        try:
            await body.mount_all(self._author_body_widgets(payload, name, color))
        except Exception:  # noqa: BLE001 - failed build leaves the shell empty; a later expand/rebuild retries
            try:
                await body.remove_children()
            except Exception:  # noqa: BLE001 - body may already be detached
                pass
            return
        finally:
            body.lazy_building = False  # type: ignore[attr-defined]
        if not any(widget is body for widget in collapsible.walk_children()):
            return
        self.call_after_refresh(self._refresh_one_author_donut, index, name, payload)

    def _author_body_widgets(self, payload: Dict[str, Any], name: str, color: str) -> List[Any]:
        extensions = author_extensions(payload, name)
        ext_chart = BarChart(classes="author-ext")
        if extensions:
            ext_chart.render_series(
                [row[0] for row in extensions],
                [[row[1] for row in extensions], [-row[2] for row in extensions]],
                [INSERTIONS_COLOR, DELETIONS_COLOR],
                stacked=False,
                orientation="horizontal",
            )

        types, counts = author_commit_types(payload, name)
        type_donut = BrailleDonut(classes="author-types")
        type_donut.render_values(counts, [COMMIT_TYPE_COLORS.get(t, "#dee2e6") for t in types], inner_ratio=0)

        hours = author_hours(payload, name)
        hour_chart = BarChart(classes="author-hours")
        hour_chart.render_series(
            [f"{hour:02d}" for hour in range(24)], [hours], [color], stacked=False, ylabel="commits"
        )

        return [
            Static("Extensions", classes="author-label"),
            ext_chart,
            Horizontal(
                Vertical(Static("Commit types", classes="author-label"), type_donut),
                Vertical(Static("Hour of day", classes="author-label"), hour_chart),
                classes="author-row",
            ),
        ]

    def _author_collapsible(
        self, payload: Dict[str, Any], index: int, name: str, colors: Dict[str, str], lazy: bool = False
    ) -> Collapsible:
        if lazy:
            body: Vertical = Vertical(id=f"author-body-{index}", classes="author-body")
            setattr(body, "lazy_author", (payload, name, colors[name]))
            setattr(body, "lazy_building", False)
        else:
            body = Vertical(*self._author_body_widgets(payload, name, colors[name]), classes="author-body")
        return Collapsible(body, title=escape(name), id=f"author-{index}")

    def _refresh_author_donuts(self, payload: Dict[str, Any], names: List[str]) -> None:
        for index, name in enumerate(names):
            self._refresh_one_author_donut(index, name, payload)

    def _refresh_one_author_donut(
        self, index: int, name: str, payload: Optional[Dict[str, Any]] = None
    ) -> None:
        payload = self.payload if payload is None else payload
        if payload is None:
            return
        try:
            donut = self.query_one(f"#author-{index} BrailleDonut", BrailleDonut)
        except Exception:  # noqa: BLE001 - the accordion may have been rebuilt
            return
        types, counts = author_commit_types(payload, name)
        donut.render_values(counts, [COMMIT_TYPE_COLORS.get(t, "#dee2e6") for t in types], inner_ratio=0)

    def _fill_table(self, names: List[str], stats: Dict[str, Dict[str, int]]) -> None:
        table = self.query_one("#contributions-table", DataTable)
        table.clear()
        for name in names:
            entry = stats[name]
            # Text (not str): DataTable parses str cells as Rich markup, so a
            # crafted author name could restyle the cell or raise MarkupError.
            table.add_row(
                Text(name),
                f"{entry['commits']:,}",
                f"{entry['insertions']:,}",
                f"{entry['deletions']:,}",
            )

    def on_resize(self) -> None:
        if self.payload is not None:
            stats = authors(self.payload)
            names = list(stats)
            self._render_donuts(names, stats, author_colors(names))
            self._refresh_author_donuts(self.payload, names)
