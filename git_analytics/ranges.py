"""Date ranges mirroring the browser's range presets.

The values are computed client-side in the web UI (``git-analytics.js``);
the TUI needs the same math so both dashboards show identical windows.
"""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional


@dataclass(frozen=True)
class DateRange:
    start: Optional[date]
    stop: Optional[date]

    def query_params(self) -> dict:
        params = {}
        if self.start is not None:
            params["start_date"] = self.start.isoformat()
        if self.stop is not None:
            params["stop_date"] = self.stop.isoformat()
        return params


@dataclass(frozen=True)
class RangePreset:
    key: str
    label: str
    kind: str
    value: int = 0


PRESETS = (
    RangePreset("days:7", "Last week", "days", 7),
    RangePreset("days:14", "Last 2 weeks", "days", 14),
    RangePreset("months:1", "Last month", "months", 1),
    RangePreset("months:3", "Last 3 months", "months", 3),
    RangePreset("months:6", "Last 6 months", "months", 6),
    RangePreset("months:12", "Last year", "months", 12),
    RangePreset("all", "All the time", "all"),
)

DEFAULT_PRESET = PRESETS[2]

_BY_KEY = {preset.key: preset for preset in PRESETS}


def get_preset(key: str) -> RangePreset:
    try:
        return _BY_KEY[key]
    except KeyError:
        raise ValueError(f"unknown range preset: {key!r}") from None


def sub_months(value: date, months: int) -> date:
    """Subtract calendar months, clamping the day like JavaScript's Date.

    ``2025-03-31`` minus one month is ``2025-02-28``, not an invalid date.
    """
    month_index = value.month - 1 - months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def compute_range(preset: RangePreset, today: Optional[date] = None) -> DateRange:
    today = today or date.today()

    if preset.kind == "all":
        return DateRange(None, None)

    if preset.kind == "days":
        if preset.value <= 0:
            raise ValueError(f"preset {preset.key!r} must have a positive day count")
        return DateRange(today - timedelta(days=preset.value), today)

    if preset.kind == "months":
        if preset.value <= 0:
            raise ValueError(f"preset {preset.key!r} must have a positive month count")
        return DateRange(sub_months(today, preset.value), today)

    raise ValueError(f"unknown range kind: {preset.kind!r}")
