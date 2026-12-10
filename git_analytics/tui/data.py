"""Pure payload accessors and chart transforms.

These functions hold the same numbers the browser dashboard plots, and they
never raise on missing sections: an empty payload yields empty series.
"""

import math
from typing import Any, Dict, List, Optional, Tuple

from rich.markup import escape


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}

# Canonical order/colors copied from the web (static/js/git-analytics.js).
COMMIT_TYPE_ORDER = ("feature", "fix", "docs", "style", "refactor", "test", "chore", "wip", "merge", "unknown")
COMMIT_TYPE_COLORS = {
    "feature": "#74c0fc",
    "fix": "#ffa8a8",
    "docs": "#ffd8a8",
    "style": "#d0bfff",
    "refactor": "#ffc078",
    "test": "#8ce99a",
    "chore": "#ced4da",
    "wip": "#faa2c1",
    "merge": "#66d9e8",
    "unknown": "#adb5bd",
}


def summary(payload: Dict[str, Any]) -> Dict[str, Any]:
    return payload.get("commits_summary") or {}


def branch(payload: Dict[str, Any]) -> Optional[str]:
    return (payload.get("additional_data") or {}).get("name_branch")


def repo_name(payload: Dict[str, Any]) -> Optional[str]:
    return (payload.get("additional_data") or {}).get("name_repo")


def bus_factor(payload: Dict[str, Any]) -> int:
    value = (payload.get("post_data") or {}).get("bus_factor", 0)
    # bools are ints in Python but not in the web's === checks; JSON 2.0
    # arrives as float and should count like JS's 2.
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return 0


def bus_factor_style(value: int) -> str:
    # Mirrors the web exactly: ===1 danger, ===2 warning, else success.
    if value == 1:
        return "danger"
    if value == 2:
        return "warning"
    return "success"


def weekly_commit_types(payload: Dict[str, Any]) -> Tuple[List[str], Dict[str, List[int]]]:
    """Return ``(weeks, {type: counts_per_week})`` with zero-filled gaps."""
    raw = _as_dict(_as_dict(payload.get("commit_type")).get("commit_type_by_week"))
    weeks = sorted(raw)
    present = {commit_type for week in raw.values() for commit_type in _as_dict(week)}

    types = [commit_type for commit_type in COMMIT_TYPE_ORDER if commit_type in present]
    types.extend(sorted(present - set(types)))

    rows: Dict[str, List[int]] = {
        commit_type: [_safe_int(_as_dict(raw[week]).get(commit_type, 0)) for week in weeks]
        for commit_type in types
    }
    return weeks, rows


def hex_to_rgb(value: str) -> Tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


# Bootstrap palette copied from the web (static/js/git-analytics.js).
BOOTSTRAP_COLORS = (
    "#74c0fc", "#ced4da", "#8ce99a", "#ffa8a8", "#ffe066",
    "#66d9e8", "#b197fc", "#ffc078", "#63e6be", "#d0bfff",
    "#faa2c1", "#b2f2bb", "#f783ac", "#adb5bd", "#f1f3f5",
    "#868e96", "#e9ecef", "#495057", "#a5d8ff", "#ffd8a8",
)

INSERTIONS_COLOR = "#8ce99a"
DELETIONS_COLOR = "#f783ac"


def authors(payload: Dict[str, Any]) -> Dict[str, Dict[str, int]]:
    """Per-author commits/insertions/deletions, sorted by author name."""
    raw = _as_dict(_as_dict(payload.get("authors_statistics")).get("authors"))
    result: Dict[str, Dict[str, int]] = {}
    for name in sorted(raw):
        stats = _as_dict(raw[name])
        result[name] = {
            "commits": _safe_int(stats.get("commits", 0)),
            "insertions": _safe_int(stats.get("insertions", 0)),
            "deletions": _safe_int(stats.get("deletions", 0)),
        }
    return result


def author_colors(names: List[str]) -> Dict[str, str]:
    return {name: BOOTSTRAP_COLORS[index % len(BOOTSTRAP_COLORS)] for index, name in enumerate(names)}


def author_commit_types(payload: Dict[str, Any], author: str) -> Tuple[List[str], List[int]]:
    raw = _as_dict(_as_dict(_as_dict(payload.get("commit_type")).get("author_commit_type_counter")).get(author))
    present = set(raw)
    types = [commit_type for commit_type in COMMIT_TYPE_ORDER if commit_type in present]
    types.extend(sorted(present - set(types)))
    return types, [_safe_int(raw[commit_type]) for commit_type in types]


def author_hours(payload: Dict[str, Any], author: str) -> List[int]:
    raw = _as_dict(_as_dict(payload.get("historical_statistics")).get("hour_of_day"))
    by_hour: Dict[int, Any] = {}
    for key, value in raw.items():
        try:
            by_hour[int(key)] = value
        except (TypeError, ValueError, OverflowError):
            continue
    return [_safe_int(_as_dict(by_hour.get(hour)).get(author, 0)) for hour in range(24)]


def _extension_rows(raw: Dict[str, Any]) -> List[Tuple[str, int, int]]:
    """Non-empty ``(extension, insertions, deletions)`` rows, biggest first."""
    rows = [
        (extension, _safe_int(_as_dict(stats).get("insertions", 0)), _safe_int(_as_dict(stats).get("deletions", 0)))
        for extension, stats in raw.items()
    ]
    rows = [row for row in rows if row[1] or row[2]]
    rows.sort(key=lambda row: row[1] + row[2], reverse=True)
    return rows


def author_extensions(payload: Dict[str, Any], author: str) -> List[Tuple[str, int, int]]:
    raw = _as_dict(_as_dict(_as_dict(payload.get("language_statistics")).get("files_extensions_by_author")).get(author))
    return _extension_rows(raw)


def extension_totals(payload: Dict[str, Any]) -> List[Tuple[str, int, int]]:
    raw = _as_dict(_as_dict(payload.get("language_statistics")).get("files_extensions_total"))
    return _extension_rows(raw)


def loc_series(payload: Dict[str, Any]) -> Tuple[List[str], List[int]]:
    """Sorted ``(dates, cumulative_lines)`` from ``lines_statistics.items``."""
    raw = _as_dict(payload.get("lines_statistics")).get("items") or []
    if not isinstance(raw, list):
        return [], []
    points = sorted(
        (str(_as_dict(item).get("date", "")), _safe_int(_as_dict(item).get("lines", 0)))
        for item in raw
        if _as_dict(item).get("date")
    )
    return [day for day, _ in points], [lines for _, lines in points]


def legend_markup(names: List[str], values: List[int], colors: Dict[str, str]) -> str:
    total = sum(values)
    if not total:
        return "no data"
    return "\n".join(
        f"[{colors[name]}]●[/] {escape(name)} {value:,} ({value * 100 / total:.0f}%)"
        for name, value in zip(names, values)
    )


WEEKDAY_LABELS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _history_series(
    section: Dict[str, Any], labels: List[str], numeric_keys: bool = False
) -> Tuple[List[str], List[str], List[List[int]]]:
    """``(labels, sorted_authors, rows)`` for stacked per-author bars."""
    if numeric_keys:
        # JSON turns int hour/day keys into strings.
        by_number: Dict[int, Any] = {}
        for key, value in section.items():
            try:
                by_number[int(key)] = _as_dict(value)
            except (TypeError, ValueError, OverflowError):
                continue
        label_rows = [by_number.get(int(label), {}) for label in labels]
    else:
        label_rows = [_as_dict(section.get(label)) for label in labels]

    names = sorted({name for row in label_rows for name in row})
    rows = [[_safe_int(row.get(name, 0)) for row in label_rows] for name in names]
    return labels, names, rows


def hour_series(payload: Dict[str, Any]) -> Tuple[List[str], List[str], List[List[int]]]:
    section = _as_dict(_as_dict(payload.get("historical_statistics")).get("hour_of_day"))
    return _history_series(section, [str(hour) for hour in range(24)], numeric_keys=True)


def weekday_series(payload: Dict[str, Any]) -> Tuple[List[str], List[str], List[List[int]]]:
    section = _as_dict(_as_dict(payload.get("historical_statistics")).get("day_of_week"))
    return _history_series(section, list(WEEKDAY_LABELS))


def day_of_month_series(payload: Dict[str, Any]) -> Tuple[List[str], List[str], List[List[int]]]:
    section = _as_dict(_as_dict(payload.get("historical_statistics")).get("day_of_month"))
    return _history_series(section, [str(day) for day in range(1, 32)], numeric_keys=True)


def working_tree_extensions(payload: Dict[str, Any]) -> List[Tuple[str, int, int]]:
    """Working-tree extension rows: ``(extension, file_count, total_lines)``.

    From ``additional_data.extension_stats`` (``FileAnalyticsEngine``);
    values arrive as ``[file_count, total_lines]`` pairs over JSON
    (tuples when built in-process). Sorted by total lines descending;
    zero rows and malformed entries are skipped. A missing key means
    the background computation is pending, failed, or the server
    predates the feature — all three render identically by design.
    Note the semantics differ from ``extension_totals`` (history churn):
    these are current working-tree contents, not insertions/deletions.
    """
    additional = payload.get("additional_data")
    if not isinstance(additional, dict):
        return []
    raw = additional.get("extension_stats")
    if not isinstance(raw, dict):
        return []
    rows: List[Tuple[str, int, int]] = []
    for extension, value in raw.items():
        if isinstance(value, (str, bytes)):
            continue
        try:
            raw_files, raw_lines = value[0], value[1]
        except (TypeError, IndexError, KeyError):
            continue
        if isinstance(raw_files, bool) or isinstance(raw_lines, bool):
            continue
        try:
            files_f, lines_f = float(raw_files), float(raw_lines)
        except (TypeError, ValueError, OverflowError):
            continue
        # Negativity is checked before truncation, matching the web:
        # -0.5 must drop the row, not truncate into a kept (0, lines) row.
        if not (math.isfinite(files_f) and math.isfinite(lines_f)):
            continue
        if files_f < 0 or lines_f < 0:
            continue
        files, lines = int(files_f), int(lines_f)
        if files or lines:
            rows.append((str(extension), files, lines))
    rows.sort(key=lambda row: (-row[2], row[0]))
    return rows
