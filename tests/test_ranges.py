from datetime import date

import pytest

from git_analytics.ranges import (
    DEFAULT_PRESET,
    PRESETS,
    RangePreset,
    compute_range,
    get_preset,
    sub_months,
)


def test_preset_table_matches_web_ui():
    assert [p.key for p in PRESETS] == [
        "days:7",
        "days:14",
        "months:1",
        "months:3",
        "months:6",
        "months:12",
        "all",
    ]
    assert [p.label for p in PRESETS] == [
        "Last week",
        "Last 2 weeks",
        "Last month",
        "Last 3 months",
        "Last 6 months",
        "Last year",
        "All the time",
    ]
    assert DEFAULT_PRESET.key == "months:1"


def test_get_preset_unknown_key_raises():
    with pytest.raises(ValueError, match="unknown range preset"):
        get_preset("weeks:3")


def test_compute_range_days_counts_back_from_today():
    result = compute_range(RangePreset("days:7", "Last week", "days", 7), today=date(2025, 7, 2))

    assert result.start == date(2025, 6, 25)
    assert result.stop == date(2025, 7, 2)


def test_compute_range_months_uses_calendar_months():
    result = compute_range(RangePreset("months:3", "Last 3 months", "months", 3), today=date(2025, 7, 2))

    assert result.start == date(2025, 4, 2)
    assert result.stop == date(2025, 7, 2)


def test_compute_range_all_has_no_bounds():
    result = compute_range(RangePreset("all", "All the time", "all"), today=date(2025, 7, 2))

    assert result.start is None
    assert result.stop is None


def test_compute_range_rejects_unknown_kind():
    with pytest.raises(ValueError):
        compute_range(RangePreset("x", "X", "weeks", 1), today=date(2025, 7, 2))


@pytest.mark.parametrize(
    "today, months, expected",
    [
        (date(2025, 3, 31), 1, date(2025, 2, 28)),
        (date(2024, 3, 31), 1, date(2024, 2, 29)),
        (date(2025, 1, 15), 1, date(2024, 12, 15)),
        (date(2025, 1, 15), 13, date(2023, 12, 15)),
        (date(2025, 1, 31), 3, date(2024, 10, 31)),
    ],
)
def test_sub_months_clamps_day_and_crosses_years(today, months, expected):
    assert sub_months(today, months) == expected


def test_query_params_omit_missing_bounds():
    preset = get_preset("months:1")
    result = compute_range(preset, today=date(2025, 7, 2))

    assert result.query_params() == {"start_date": "2025-06-02", "stop_date": "2025-07-02"}
    assert compute_range(get_preset("all")).query_params() == {}
