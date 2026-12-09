from git_analytics.tui.data import (
    branch,
    bus_factor,
    bus_factor_style,
    hex_to_rgb,
    summary,
    weekly_commit_types,
)

PAYLOAD = {
    "commits_summary": {
        "total_number_authors": 2,
        "total_number_commit": 5,
        "date_first_commit": "2025-01-01",
        "date_last_commit": "2025-02-01",
    },
    "additional_data": {"name_branch": "main"},
    "post_data": {"bus_factor": 2},
    "commit_type": {
        "commit_type_by_week": {
            "2025-W05": {"fix": 1},
            "2025-W03": {"feature": 2, "fix": 1},
            "2025-W04": {"unknown": 1},
        }
    },
}


def test_summary_and_branch():
    assert summary(PAYLOAD)["total_number_commit"] == 5
    assert branch(PAYLOAD) == "main"


def test_missing_sections_are_safe():
    assert summary({}) == {}
    assert branch({}) is None
    assert bus_factor({}) == 0
    assert weekly_commit_types({}) == ([], {})


def test_bus_factor():
    assert bus_factor(PAYLOAD) == 2
    assert bus_factor({"post_data": {"bus_factor": "x"}}) == 0


def test_bus_factor_style():
    assert bus_factor_style(1) == "danger"
    assert bus_factor_style(2) == "warning"
    assert bus_factor_style(3) == "success"
    assert bus_factor_style(10) == "success"


def test_weekly_weeks_are_sorted_and_zero_filled():
    weeks, rows = weekly_commit_types(PAYLOAD)

    assert weeks == ["2025-W03", "2025-W04", "2025-W05"]
    assert rows["feature"] == [2, 0, 0]
    assert rows["fix"] == [1, 0, 1]
    assert rows["unknown"] == [0, 1, 0]


def test_weekly_types_use_the_canonical_order():
    _, rows = weekly_commit_types(PAYLOAD)

    assert list(rows) == ["feature", "fix", "unknown"]


def test_weekly_extra_types_are_appended_alphabetically():
    payload = {
        "commit_type": {
            "commit_type_by_week": {
                "2025-W01": {"zeta": 1, "fix": 2},
                "2025-W02": {"alpha": 1},
            }
        }
    }

    _, rows = weekly_commit_types(payload)

    assert list(rows) == ["fix", "alpha", "zeta"]


def test_hex_to_rgb():
    assert hex_to_rgb("#74c0fc") == (116, 192, 252)
    assert hex_to_rgb("adb5bd") == (173, 181, 189)
