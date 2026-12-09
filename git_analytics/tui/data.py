"""Pure payload accessors and chart transforms.

These functions hold the same numbers the browser dashboard plots, and they
never raise on missing sections: an empty payload yields empty series.
"""

from typing import Any, Dict, List, Optional, Tuple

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
