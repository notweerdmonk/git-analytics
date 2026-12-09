"""Endpoint addressing shared by the CLI, the server, and the TUI client."""

import os
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

DEFAULT_TCP_HOST = "127.0.0.1"
DEFAULT_TCP_PORT = 8000


def default_uds_path() -> str:
    """Stable per-user socket path, so one default local instance runs.

    ``XDG_RUNTIME_DIR`` is user-owned and cleaned at logout; ``/tmp`` is the
    portable fallback. The socket is created mode 0600.
    """
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir and os.path.isdir(runtime_dir) and os.access(runtime_dir, os.W_OK):
        return os.path.join(runtime_dir, "git-analytics.sock")
    return f"/tmp/git-analytics-{os.getuid()}.sock"


@dataclass(frozen=True)
class Endpoint:
    kind: str
    host: Optional[str] = None
    port: Optional[int] = None
    path: Optional[str] = None

    def url(self) -> str:
        if self.kind == "uds":
            return f"unix://{self.path}"
        return f"http://{self.host}:{self.port}"

    def display(self) -> str:
        return self.url()


def _parse_http(value: str) -> Endpoint:
    parts = urlsplit(value)
    if not parts.hostname:
        raise ValueError(f"missing host in endpoint: {value!r}")
    try:
        port = parts.port or DEFAULT_TCP_PORT
    except ValueError as exc:
        raise ValueError(f"invalid port in endpoint: {value!r}") from exc
    return Endpoint("tcp", host=parts.hostname, port=port)


def parse_endpoint(value: Optional[str]) -> Endpoint:
    """Parse ``--connect`` values.

    Accepts ``http://host[:port]``, ``unix:///path``, ``unix:/path``, a bare
    socket path, ``host:port``, ``host``, or nothing (default Unix socket).
    """
    if not value:
        return Endpoint("uds", path=default_uds_path())

    if value.startswith(("https://", "wss://")):
        raise ValueError(f"only http:// endpoints are supported, got {value!r}")

    if value.startswith("http://"):
        return _parse_http(value)

    if value.startswith("unix://"):
        path = value[len("unix://") :]
        if not path:
            raise ValueError("unix:// endpoint is missing a socket path")
        return Endpoint("uds", path=path)

    if value.startswith("unix:"):
        path = value[len("unix:") :]
        if not path:
            raise ValueError("unix: endpoint is missing a socket path")
        return Endpoint("uds", path=path)

    if value.startswith(("/", "./", "../")):
        return Endpoint("uds", path=value)

    if ":" in value:
        host, _, port_str = value.rpartition(":")
        if not host:
            raise ValueError(f"missing host in endpoint: {value!r}")
        try:
            port = int(port_str)
        except ValueError as exc:
            raise ValueError(f"invalid port in endpoint: {value!r}") from exc
        return Endpoint("tcp", host=host, port=port)

    return Endpoint("tcp", host=value, port=DEFAULT_TCP_PORT)
