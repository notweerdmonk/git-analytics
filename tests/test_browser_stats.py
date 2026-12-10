"""Browser Stats panel wiring: markup and renderer are present and linked."""

from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "git_analytics" / "static"


def test_stats_panel_markup_and_renderer_wired():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "js" / "git-analytics.js").read_text(encoding="utf-8")

    assert 'data-view="stats"' in html
    assert 'id="chartWorkingTree"' in html
    assert 'id="workingTreeSummary"' in html
    assert 'id="workingTreeEmpty"' in html

    assert "function renderWorkingTreeExtensions(stats)" in js
    assert "renderWorkingTreeExtensions(stats)" in js
    assert "extension_stats" in js
