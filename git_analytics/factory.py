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


def build_engine(repo_path: str = ".", include_file_stats: bool = False) -> CommitAnalyticsEngine:
    """Build the engine for ``repo_path``.

    ``include_file_stats`` adds the working-tree ``extension_stats`` payload the
    browser receives. It is skipped for the TUI, which never reads it, and it
    walks the checkout rather than the history, so it can be slow.
    """
    repo = Repo(repo_path)
    additional_data: Dict[str, Any] = {
        "name_branch": repo.active_branch.name,
        "name_repo": Path(repo_path).resolve().name,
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
