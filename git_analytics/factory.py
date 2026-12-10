"""Engine construction and payload normalization shared by every mode.

The server, the local parent, and the tests must build the engine the same
way, otherwise the payload could drift between the browser and the TUI.
"""

from pathlib import Path
from typing import Any, Dict, List

from git import Repo

from git_analytics.analyzers import (
    AuthorsStatisticsAnalyzer,
    CommitsSummaryAnalyzer,
    CommitTypeAnalyzer,
    HistoricalStatisticsAnalyzer,
    LanguageAnalyzer,
    LinesAnalyzer,
)
from git_analytics.engine import CommitAnalyticsEngine, FileAnalyticsEngine
from git_analytics.entities import AnalyticsResult
from git_analytics.interfaces import CommitAnalyzer
from git_analytics.sources import GitCommitSource


def make_analyzers() -> List[CommitAnalyzer]:
    return [
        AuthorsStatisticsAnalyzer(),
        CommitsSummaryAnalyzer(),
        CommitTypeAnalyzer(),
        HistoricalStatisticsAnalyzer(),
        LanguageAnalyzer(),
        LinesAnalyzer(),
    ]


def _repo_name(repo: Repo) -> str:
    """Display name for the title bar.

    Prefer the working-tree directory; for bare repos fall back to the git
    dir name with any trailing ``.git`` stripped. A path pointing at a
    ``.git`` directory still resolves via ``working_tree_dir``.
    """
    if repo.working_tree_dir:
        return Path(repo.working_tree_dir).resolve().name
    return Path(repo.git_dir).resolve().name.removesuffix(".git")


def build_engine(repo_path: str = ".", include_file_stats: bool = False) -> CommitAnalyticsEngine:
    """Build the engine for ``repo_path``.

    ``include_file_stats`` adds the working-tree ``extension_stats`` payload
    synchronously. Server modes compute it in the background instead (see
    ``main``); this parameter remains for embedders/tests that want the
    value eagerly. The TUI Stats pane and the browser Stats panel display
    it when present.
    """
    repo = Repo(repo_path)
    try:
        branch_name = repo.active_branch.name
    except TypeError:  # detached HEAD: active_branch is unavailable
        branch_name = f"(detached {repo.head.commit.hexsha[:7]})"
    additional_data: Dict[str, Any] = {
        "name_branch": branch_name,
        "name_repo": _repo_name(repo),
    }

    if include_file_stats:
        additional_data["extension_stats"] = FileAnalyticsEngine(repo_path).run()

    return CommitAnalyticsEngine(
        source=GitCommitSource(repo),
        analyzers_factory=make_analyzers,
        additional_data=additional_data,
    )


def make_json_payload(result: Dict[str, AnalyticsResult]) -> Dict[str, Any]:
    """Convert engine output to the exact shape served by ``/api/statistics``."""
    return {key: dict(value) for key, value in result.items()}
