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
    # The definition alone contains the substring; require the distinct
    # call site in loadAndRender too (definition + call = 2 occurrences).
    assert js.count("renderWorkingTreeExtensions(stats)") >= 2
    assert "extension_stats" in js
    for element_id in ("workingTreeSummary", "workingTreeEmpty"):
        assert f'getElementById("{element_id}")' in js
    assert 'renderChart("chartWorkingTree"' in js
    assert 'href="#stats"' in html


def test_server_strings_are_escaped_before_inner_html():
    js = (STATIC / "js" / "git-analytics.js").read_text(encoding="utf-8")

    assert "function escapeHtml(value)" in js
    assert "${escapeHtml(stats.additional_data.name_branch)}" in js
    assert "${escapeHtml(author)}" in js
    assert "${stats.additional_data.name_branch}" not in js
    assert "${author}" not in js
