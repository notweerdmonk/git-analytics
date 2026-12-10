from abc import ABC, abstractmethod
from datetime import date
from typing import Any, Dict, Iterator, Optional, Protocol

from git_analytics.entities import AnalyticsCommit, AnalyticsResult


class CommitSource(ABC):
    @abstractmethod
    def iter_commits(self) -> Iterator[AnalyticsCommit]: ...


class StatsEngine(Protocol):
    """Anything the web resource can call: the raw engine or a wrapper.

    Returns a plain JSON-ready mapping; analyzer sections are
    ``AnalyticsResult`` dataclasses, ``post_data``/``additional_data`` are
    plain dicts.
    """

    def run(
        self,
        start_date: Optional[date] = None,
        stop_date: Optional[date] = None,
    ) -> Dict[str, Any]: ...


class CommitAnalyzer(ABC):
    name: str

    @abstractmethod
    def process(self, commit: AnalyticsCommit) -> None: ...

    @abstractmethod
    def result(self) -> AnalyticsResult: ...
