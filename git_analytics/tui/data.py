"""Pure payload accessors and chart transforms.

These functions hold the same numbers the browser dashboard plots, and they
never raise on missing sections: an empty payload yields empty series.
"""

from typing import Any, Dict, List, Optional, Tuple

from rich.markup import escape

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
    return value if isinstance(value, int) else 0


def bus_factor_style(value: int) -> str:
    if value <= 1:
        return "danger"
    if value == 2:
        return "warning"
    return "success"


def weekly_commit_types(payload: Dict[str, Any]) -> Tuple[List[str], Dict[str, List[int]]]:
    """Return ``(weeks, {type: counts_per_week})`` with zero-filled gaps."""
    raw = (payload.get("commit_type") or {}).get("commit_type_by_week") or {}
    weeks = sorted(raw)
    present = {commit_type for week in raw.values() for commit_type in week}

    types = [commit_type for commit_type in COMMIT_TYPE_ORDER if commit_type in present]
    types.extend(sorted(present - set(types)))

    rows: Dict[str, List[int]] = {
        commit_type: [int(raw[week].get(commit_type, 0)) for week in weeks] for commit_type in types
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
    raw = (payload.get("authors_statistics") or {}).get("authors") or {}
    result: Dict[str, Dict[str, int]] = {}
    for name in sorted(raw):
        stats = raw[name] or {}
        result[name] = {
            "commits": int(stats.get("commits", 0) or 0),
            "insertions": int(stats.get("insertions", 0) or 0),
            "deletions": int(stats.get("deletions", 0) or 0),
        }
    return result


def author_colors(names: List[str]) -> Dict[str, str]:
    return {name: BOOTSTRAP_COLORS[index % len(BOOTSTRAP_COLORS)] for index, name in enumerate(names)}


def author_commit_types(payload: Dict[str, Any], author: str) -> Tuple[List[str], List[int]]:
    raw = ((payload.get("commit_type") or {}).get("author_commit_type_counter") or {}).get(author) or {}
    present = set(raw)
    types = [commit_type for commit_type in COMMIT_TYPE_ORDER if commit_type in present]
    types.extend(sorted(present - set(types)))
    return types, [int(raw[commit_type]) for commit_type in types]


def author_hours(payload: Dict[str, Any], author: str) -> List[int]:
    raw = (payload.get("historical_statistics") or {}).get("hour_of_day") or {}
    by_hour = {int(key): value for key, value in raw.items()}
    return [int((by_hour.get(hour) or {}).get(author, 0)) for hour in range(24)]


def _extension_rows(raw: Dict[str, Any]) -> List[Tuple[str, int, int]]:
    """Non-empty ``(extension, insertions, deletions)`` rows, biggest first."""
    rows = [
        (extension, int(stats.get("insertions", 0) or 0), int(stats.get("deletions", 0) or 0))
        for extension, stats in raw.items()
    ]
    rows = [row for row in rows if row[1] or row[2]]
    rows.sort(key=lambda row: row[1] + row[2], reverse=True)
    return rows


def author_extensions(payload: Dict[str, Any], author: str) -> List[Tuple[str, int, int]]:
    raw = ((payload.get("language_statistics") or {}).get("files_extensions_by_author") or {}).get(author) or {}
    return _extension_rows(raw)


def extension_totals(payload: Dict[str, Any]) -> List[Tuple[str, int, int]]:
    raw = (payload.get("language_statistics") or {}).get("files_extensions_total") or {}
    return _extension_rows(raw)


def loc_series(payload: Dict[str, Any]) -> Tuple[List[str], List[int]]:
    """Sorted ``(dates, cumulative_lines)`` from ``lines_statistics.items``."""
    raw = (payload.get("lines_statistics") or {}).get("items") or []
    points = sorted(
        (str(item.get("date", "")), int(item.get("lines", 0) or 0)) for item in raw if item.get("date")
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
        by_number = {int(key): value or {} for key, value in section.items()}
        label_rows = [by_number.get(int(label), {}) for label in labels]
    else:
        label_rows = [section.get(label) or {} for label in labels]

    names = sorted({name for row in label_rows for name in row})
    rows = [[int(row.get(name, 0) or 0) for row in label_rows] for name in names]
    return labels, names, rows


def hour_series(payload: Dict[str, Any]) -> Tuple[List[str], List[str], List[List[int]]]:
    section = (payload.get("historical_statistics") or {}).get("hour_of_day") or {}
    return _history_series(section, [str(hour) for hour in range(24)], numeric_keys=True)


def weekday_series(payload: Dict[str, Any]) -> Tuple[List[str], List[str], List[List[int]]]:
    section = (payload.get("historical_statistics") or {}).get("day_of_week") or {}
    return _history_series(section, list(WEEKDAY_LABELS))


def day_of_month_series(payload: Dict[str, Any]) -> Tuple[List[str], List[str], List[List[int]]]:
    section = (payload.get("historical_statistics") or {}).get("day_of_month") or {}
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
            files, lines = int(value[0]), int(value[1])
        except (TypeError, ValueError, IndexError, KeyError, OverflowError):
            continue
        if files < 0 or lines < 0:
            continue
        if files or lines:
            rows.append((str(extension), files, lines))
    rows.sort(key=lambda row: (-row[2], row[0]))
    return rows
