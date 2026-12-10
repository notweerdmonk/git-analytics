from git_analytics.tui.data import (
    author_colors,
    author_commit_types,
    author_extensions,
    author_hours,
    authors,
    branch,
    bus_factor,
    bus_factor_style,
    day_of_month_series,
    extension_totals,
    hex_to_rgb,
    hour_series,
    legend_markup,
    loc_series,
    repo_name,
    summary,
    weekday_series,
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


def test_repo_name():
    assert repo_name({"additional_data": {"name_repo": "git-analytics"}}) == "git-analytics"
    assert repo_name({}) is None
    assert repo_name({"additional_data": {}}) is None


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


AUTHORS_PAYLOAD = {
    "authors_statistics": {
        "authors": {
            "Zoe": {"commits": 2, "insertions": 10, "deletions": 5},
            "Ann": {"commits": 5, "insertions": 100, "deletions": 20},
        }
    },
    "commit_type": {"author_commit_type_counter": {"Ann": {"fix": 1, "feature": 2}}},
    "historical_statistics": {"hour_of_day": {"9": {"Ann": 3}, "10": {"Ann": 1}}},
    "language_statistics": {
        "files_extensions_by_author": {
            "Ann": {
                "py": {"insertions": 10, "deletions": 2},
                "md": {"insertions": 0, "deletions": 0},
                "js": {"insertions": 1, "deletions": 4},
            }
        }
    },
}


def test_authors_are_sorted_with_int_fields():
    values = authors(AUTHORS_PAYLOAD)

    assert list(values) == ["Ann", "Zoe"]
    assert values["Ann"] == {"commits": 5, "insertions": 100, "deletions": 20}


def test_authors_missing_sections_are_safe():
    assert authors({}) == {}
    assert author_commit_types({}, "Ann") == ([], [])
    assert author_hours({}, "Ann") == [0] * 24
    assert author_extensions({}, "Ann") == []


def test_author_colors_are_stable():
    first = author_colors(["Ann", "Bob"])
    second = author_colors(["Ann", "Bob"])

    assert first == second
    assert first["Ann"] != first["Bob"]


def test_author_commit_types_use_the_canonical_order():
    types, counts = author_commit_types(AUTHORS_PAYLOAD, "Ann")

    assert types == ["feature", "fix"]
    assert counts == [2, 1]


def test_author_hours_accept_string_keys():
    hours = author_hours(AUTHORS_PAYLOAD, "Ann")

    assert len(hours) == 24
    assert hours[9] == 3
    assert hours[10] == 1


def test_author_extensions_are_sorted_and_zero_rows_dropped():
    rows = author_extensions(AUTHORS_PAYLOAD, "Ann")

    assert rows == [("py", 10, 2), ("js", 1, 4)]


def test_legend_markup_shows_share_or_no_data():
    legend = legend_markup(["Ann", "Bob"], [3, 1], {"Ann": "#8ce99a", "Bob": "#f783ac"})

    assert "Ann 3 (75%)" in legend
    assert "Bob 1 (25%)" in legend
    assert legend_markup(["Ann"], [0, 0][:1], {"Ann": "#8ce99a"}) == "no data"


def test_extension_totals_are_sorted_and_zero_rows_dropped():
    payload = {
        "language_statistics": {
            "files_extensions_total": {
                "md": {"insertions": 0, "deletions": 0},
                "py": {"insertions": 30, "deletions": 10},
                "js": {"insertions": 5, "deletions": 20},
            }
        }
    }

    assert extension_totals(payload) == [("py", 30, 10), ("js", 5, 20)]
    assert extension_totals({}) == []


def test_loc_series_is_sorted_and_empty_safe():
    payload = {
        "lines_statistics": {
            "items": [
                {"date": "2025-01-03", "lines": 30},
                {"date": "2025-01-01", "lines": 10},
            ]
        }
    }

    assert loc_series(payload) == (["2025-01-01", "2025-01-03"], [10, 30])
    assert loc_series({}) == ([], [])


HISTORY_PAYLOAD = {
    "historical_statistics": {
        "hour_of_day": {"9": {"Ann": 2}, "10": {"Bob": 1, "Ann": 1}},
        "day_of_week": {"Monday": {"Ann": 3}, "Sunday": {"Bob": 2}},
        "day_of_month": {"5": {"Ann": 4}},
    }
}


def test_hour_series_zero_fills_and_sorts_authors():
    labels, names, rows = hour_series(HISTORY_PAYLOAD)

    assert labels == [str(hour) for hour in range(24)]
    assert names == ["Ann", "Bob"]
    assert rows[0][9] == 2
    assert rows[0][10] == 1
    assert rows[1][10] == 1
    assert rows[1][9] == 0


def test_weekday_series_keeps_week_order():
    labels, names, rows = weekday_series(HISTORY_PAYLOAD)

    assert labels[0] == "Monday"
    assert labels[6] == "Sunday"
    assert rows[names.index("Ann")][0] == 3
    assert rows[names.index("Bob")][6] == 2


def test_day_of_month_series_has_31_labels():
    labels, names, rows = day_of_month_series(HISTORY_PAYLOAD)

    assert len(labels) == 31
    assert labels[4] == "5"
    assert rows[names.index("Ann")][4] == 4


def test_history_series_are_empty_safe():
    for series in (hour_series, weekday_series, day_of_month_series):
        _, names, rows = series({})

        assert names == []
        assert rows == []


def test_legend_markup_escapes_author_names():
    legend = legend_markup(["A[red]B"], [1], {"A[red]B": "#8ce99a"})

    assert "\\[red]" in legend


def test_bus_factor_rejects_bool_and_accepts_integral_float():
    assert bus_factor({"post_data": {"bus_factor": True}}) == 0
    assert bus_factor({"post_data": {"bus_factor": 2.0}}) == 2
    assert bus_factor({"post_data": {"bus_factor": 1.5}}) == 0
    # Web parity: only ===1 is danger; 0 (missing) is success there.
    assert bus_factor_style(0) == "success"


def test_malformed_sections_never_raise():
    assert weekly_commit_types({"commit_type": {"commit_type_by_week": {"2025-W01": "oops"}}}) == (
        ["2025-W01"],
        {},
    )
    assert authors({"authors_statistics": {"authors": {"A": "oops"}}}) == {
        "A": {"commits": 0, "insertions": 0, "deletions": 0}
    }
    assert hour_series({"historical_statistics": {"hour_of_day": {"x": {"A": 1}}}})[1] == []
    assert loc_series({"lines_statistics": {"items": ["oops", {"date": "2025-01-01", "lines": "x"}]}}) == (
        ["2025-01-01"],
        [0],
    )
