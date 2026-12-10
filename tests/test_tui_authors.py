from datetime import date
from typing import Any, Dict, Optional

import pytest
from textual.widgets import Collapsible, DataTable, Static

from git_analytics.endpoints import Endpoint
from git_analytics.ranges import compute_range
from git_analytics.tui import app as app_module
from git_analytics.tui.app import GitAnalyticsApp
from git_analytics.tui.views.authors import AuthorsView
from git_analytics.tui.widgets import BarChart, BrailleDonut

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
            "Ann": {
                "py": {"insertions": 80, "deletions": 5},
                "md": {"insertions": 20, "deletions": 5},
            },
            "Bob": {"py": {"insertions": 20, "deletions": 40}},
        }
    },
    "commit_type": {
        "author_commit_type_counter": {
            "Ann": {"feature": 2, "fix": 1},
            "Bob": {"fix": 1},
        }
    },
    "historical_statistics": {"hour_of_day": {"9": {"Ann": 2}, "10": {"Bob": 1}}},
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
async def test_authors_view_renders_charts_donuts_table_and_accordion():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)

        chart = view.query_one("#ins-del-chart", BarChart)
        assert str(chart.render()).strip()

        legend = str(view.query_one("#ins-del-legend", Static).render())
        assert "Insertions" in legend
        assert "Deletions" in legend

        churn_donut = view.query_one("#churn-donut", BrailleDonut)
        churn_rendered = str(churn_donut.render())
        assert any(0x2800 <= ord(char) <= 0x28FF for char in churn_rendered)
        totals_rendered = str(view.query_one("#totals-donut", BrailleDonut).render())
        assert any(0x2800 <= ord(char) <= 0x28FF for char in totals_rendered)

        churn_legend = str(view.query_one("#churn-legend", Static).render())
        assert "Ann 110" in churn_legend
        assert "Bob 60" in churn_legend

        table = view.query_one("#contributions-table", DataTable)
        assert table.row_count == 2

        collapsibles = list(view.query(Collapsible))
        assert len(collapsibles) == 2
        assert {item.title for item in collapsibles} == {"Ann", "Bob"}


@pytest.mark.asyncio
async def test_authors_view_handles_a_missing_payload():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider({}))

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        assert view.query_one("#contributions-table", DataTable).row_count == 0
        assert list(view.query(Collapsible)) == []
        assert str(view.query_one("#ins-del-chart", BarChart).render()).strip()


@pytest.mark.asyncio
async def test_authors_view_survives_reload_without_duplicate_ids():
    """Regression: a second render must not collide with the pruned accordion.

    `_fill_accordion` previously removed and re-mounted `author-N` widgets
    without awaiting the prune, raising `DuplicateIds` on reload.
    """
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        assert len(list(view.query(Collapsible))) == 2

        await pilot.press("R")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        collapsibles = list(view.query(Collapsible))
        assert len(collapsibles) == 2
        assert {item.title for item in collapsibles} == {"Ann", "Bob"}
        assert view.query_one("#contributions-table", DataTable).row_count == 2


@pytest.mark.asyncio
async def test_accordion_donut_rerenders_on_terminal_resize():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        collapsible = view.query_one(Collapsible)
        # Programmatic expand: at 120x40 the accordion title is below the fold.
        collapsible.collapsed = False
        await pilot.pause()
        await pilot.pause()

        donut = view.query_one("#author-0 BrailleDonut", BrailleDonut)
        before = str(donut.render())

        await pilot.resize_terminal(200, 55)
        await pilot.pause()
        await pilot.pause()

        after = str(donut.render())
        assert after.strip()
        assert after != before


@pytest.mark.asyncio
async def test_churn_legend_lists_all_authors():
    payload = {
        "authors_statistics": {
            "authors": {
                f"Author{i}": {"commits": 1, "insertions": 10 * (i + 1), "deletions": 1}
                for i in range(6)
            }
        }
    }
    app = GitAnalyticsApp(ENDPOINT, FakeProvider(payload))

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        legend = str(view.query_one("#churn-legend", Static).render())
        for index in range(6):
            assert f"Author{index}" in legend


@pytest.mark.asyncio
async def test_authors_view_survives_rapid_triple_reload():
    """Stress the exclusive rebuild worker: three reloads back-to-back
    cancel in-flight accordion rebuilds; the final state must be exact."""
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(120, 40)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        assert len(list(view.query(Collapsible))) == 2

        for _ in range(3):
            await pilot.press("R")
            await pilot.pause()

        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        collapsibles = list(view.query(Collapsible))
        assert len(collapsibles) == 2
        assert {item.title for item in collapsibles} == {"Ann", "Bob"}


def _many_authors_payload(count: int) -> Dict[str, Any]:
    return {
        "authors_statistics": {
            "authors": {
                f"Author{i:02d}": {"commits": i + 1, "insertions": 100 + i, "deletions": 10 + i}
                for i in range(count)
            }
        },
        "language_statistics": {
            "files_extensions_by_author": {
                f"Author{i:02d}": {"py": {"insertions": 50 + i, "deletions": 5}} for i in range(count)
            }
        },
        "commit_type": {
            "author_commit_type_counter": {f"Author{i:02d}": {"feature": 1} for i in range(count)}
        },
        "historical_statistics": {"hour_of_day": {"9": {"Author00": 1}}},
    }


@pytest.mark.asyncio
async def test_accordion_bodies_are_eager_below_the_lazy_threshold():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        first = view.query(Collapsible).first()
        assert first.collapsed is True
        # Built eagerly: charts exist before any expand.
        assert list(first.query(BarChart))


@pytest.mark.asyncio
async def test_accordion_bodies_build_lazily_on_expand_above_threshold():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider(_many_authors_payload(26)))

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        collapsibles = list(view.query(Collapsible))
        assert len(collapsibles) == 26

        first = collapsibles[0]
        assert list(first.query(BarChart)) == []

        first.collapsed = False
        await pilot.pause()
        await pilot.pause()

        assert list(first.query(BarChart))
        donut = first.query_one("BrailleDonut", BrailleDonut)
        rendered = str(donut.render())
        assert any(0x2800 <= ord(char) <= 0x28FF for char in rendered)
        # Sized by the real layout (not the 8-column pre-layout fallback).
        assert max(len(line) for line in rendered.splitlines()) > 8


@pytest.mark.asyncio
async def test_eager_accordion_donut_paints_at_expanded_size():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        view.query_one(Collapsible).collapsed = False
        await pilot.pause()
        await pilot.pause()

        donut = view.query_one("#author-0 BrailleDonut", BrailleDonut)
        assert donut.size.width > 8
        rendered = str(donut.render())
        assert max(len(line) for line in rendered.splitlines()) > 8


@pytest.mark.asyncio
async def test_reselecting_authors_preserves_expanded_state():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider())

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        collapsible = view.query_one(Collapsible)
        collapsible.collapsed = False
        await pilot.pause()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        assert view.query_one(Collapsible) is collapsible
        assert collapsible.collapsed is False


@pytest.mark.asyncio
async def test_lazy_collapsible_stamp_carries_its_payload():
    app = GitAnalyticsApp(ENDPOINT, FakeProvider(_many_authors_payload(26)))

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()

        view = app.query_one("#view-authors", AuthorsView)
        body = view.query_one("#author-body-0")
        stamp = body.lazy_author  # type: ignore[attr-defined]
        assert stamp[0] is view.payload
        assert stamp[1] == "Author00"


@pytest.mark.asyncio
async def test_markup_in_author_names_does_not_crash_views():
    payload = {
        "authors_statistics": {
            "authors": {"[/]": {"commits": 1, "insertions": 2, "deletions": 1}}
        },
        "commit_type": {"author_commit_type_counter": {"[/]": {"feature": 1}}},
        "historical_statistics": {"hour_of_day": {"9": {"[/]": 1}}},
    }
    app = GitAnalyticsApp(ENDPOINT, FakeProvider(payload))

    async with app.run_test(size=(160, 48)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("2")
        await pilot.pause()
        await pilot.pause()
        table = app.query_one("#contributions-table", DataTable)
        assert table.row_count == 1

        await pilot.press("4")
        await pilot.pause()
        await pilot.pause()
        assert app.active_view == "commits"
