"""Data provider contract used by the TUI.

``HttpStatsProvider`` already satisfies this protocol; the protocol exists so
tests can inject a fake without touching sockets.
"""

from datetime import date
from typing import Any, Dict, Optional, Protocol


class StatsProvider(Protocol):
    def fetch(self, start: Optional[date], stop: Optional[date]) -> Dict[str, Any]: ...
