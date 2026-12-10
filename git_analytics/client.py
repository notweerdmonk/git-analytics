"""HTTP-JSON client used by the TUI.

Both the local socket and the remote TCP daemon speak the same protocol; only
the connection factory differs.
"""

import http.client
import json
import socket
from datetime import date
from typing import Any, Dict, Optional
from urllib.parse import urlencode

from git_analytics.endpoints import Endpoint
from git_analytics.ranges import DateRange


class ProviderError(RuntimeError):
    """Raised when the statistics endpoint cannot be read."""


# Hard cap on one statistics response. Legit payloads are single-digit
# megabytes even for large histories; this only stops a hostile or broken
# server from exhausting client memory.
_MAX_RESPONSE_BYTES = 64 * 1024 * 1024


class UnixHTTPConnection(http.client.HTTPConnection):
    """``HTTPConnection`` that dials an ``AF_UNIX`` socket."""

    def __init__(self, path: str, timeout: float = 300.0) -> None:
        super().__init__("localhost", timeout=timeout)
        self._socket_path = path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._socket_path)
        self.sock = sock


class HttpStatsProvider:
    def __init__(self, endpoint: Endpoint, timeout: float = 300.0) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    def fetch(self, start: Optional[date], stop: Optional[date]) -> Dict[str, Any]:
        target = "/api/statistics"
        params = DateRange(start, stop).query_params()
        if params:
            target = f"{target}?{urlencode(params)}"

        connection: Optional[http.client.HTTPConnection] = None
        try:
            if self.endpoint.kind == "uds":
                connection = UnixHTTPConnection(str(self.endpoint.path), self.timeout)
            else:
                connection = http.client.HTTPConnection(
                    str(self.endpoint.host), self.endpoint.port, timeout=self.timeout
                )
            connection.request("GET", target, headers={"Accept": "application/json"})
            response = connection.getresponse()
            body = response.read(_MAX_RESPONSE_BYTES + 1)
        except (OSError, OverflowError, http.client.HTTPException) as exc:
            raise ProviderError(f"cannot reach {self.endpoint.display()}: {exc}") from exc
        finally:
            if connection is not None:
                connection.close()

        if len(body) > _MAX_RESPONSE_BYTES:
            raise ProviderError(
                f"{self.endpoint.display()} returned an oversized statistics payload "
                f"(>{_MAX_RESPONSE_BYTES} bytes)"
            )

        if response.status != 200:
            raise ProviderError(f"{self.endpoint.display()} returned HTTP {response.status} {response.reason}")

        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise ProviderError(f"{self.endpoint.display()} returned invalid JSON: {exc}") from exc

        if not isinstance(payload, dict):
            raise ProviderError(f"{self.endpoint.display()} returned unexpected JSON: {type(payload).__name__}")

        return payload
