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
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return f"/tmp/git-analytics-{uid}.sock"


@dataclass(frozen=True)
class Endpoint:
    kind: str
    host: Optional[str] = None
    port: Optional[int] = None
    path: Optional[str] = None

    def url(self) -> str:
        if self.kind == "uds":
            return f"unix://{self.path}"
        host = self.host or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        return f"http://{host}:{self.port}"

    def display(self) -> str:
        return self.url()


def _validated_port(port_str: str, value: str) -> int:
    try:
        port = int(port_str)
    except ValueError:
        raise ValueError(f"invalid port in endpoint: {value!r}") from None
    if not 1 <= port <= 65535:
        raise ValueError(f"invalid port in endpoint: {value!r}")
    return port


def _parse_http(value: str) -> Endpoint:
    parts = urlsplit(value)
    if not parts.hostname:
        raise ValueError(f"missing host in endpoint: {value!r}")
    if parts.username or parts.password:
        raise ValueError(f"userinfo is not supported in endpoint: {value!r}")
    if parts.path not in ("", "/"):
        raise ValueError(f"endpoint path is not supported: {value!r}")
    if parts.query or parts.fragment:
        raise ValueError(f"endpoint query/fragment are not supported: {value!r}")
    try:
        parsed_port = parts.port
    except ValueError as exc:
        raise ValueError(f"invalid port in endpoint: {value!r}") from exc
    if parsed_port is None:
        port = DEFAULT_TCP_PORT
    elif not 1 <= parsed_port <= 65535:
        raise ValueError(f"invalid port in endpoint: {value!r}")
    else:
        port = parsed_port
    return Endpoint("tcp", host=parts.hostname, port=port)


def parse_endpoint(value: Optional[str]) -> Endpoint:
    """Parse ``--connect`` values.

    Accepts ``http://host[:port]``, ``unix:///path``, ``unix:/path``, a bare
    socket path, ``host:port``, ``host``, or nothing (default Unix socket).
    """
    if not value:
        return Endpoint("uds", path=default_uds_path())

    lower = value.lower()
    if lower.startswith(("https://", "ws://", "wss://")):
        raise ValueError(f"only http:// endpoints are supported, got {value!r}")

    if lower.startswith("http://"):
        return _parse_http(value)

    if lower.startswith("unix://"):
        parts = urlsplit(value)
        if parts.netloc not in ("", "localhost"):
            raise ValueError(f"unix:// endpoint host is not supported: {value!r}")
        if not parts.path:
            raise ValueError("unix:// endpoint is missing a socket path")
        return Endpoint("uds", path=parts.path)

    if lower.startswith("unix:"):
        path = value[len("unix:") :]
        if not path:
            raise ValueError("unix: endpoint is missing a socket path")
        return Endpoint("uds", path=path)

    if "://" in value:
        raise ValueError(f"unsupported endpoint scheme: {value!r}")

    # Bare socket paths: absolute/relative with separators, or *.sock names.
    if value.startswith(("/", "./", "../")) or "/" in value or value.endswith(".sock"):
        return Endpoint("uds", path=value)

    # Bracketed IPv6: [host] or [host]:port.
    if value.startswith("["):
        end = value.find("]")
        if end == -1:
            raise ValueError(f"invalid bracketed host in endpoint: {value!r}")
        host = value[1:end]
        rest = value[end + 1 :]
        if not host:
            raise ValueError(f"missing host in endpoint: {value!r}")
        if rest.startswith(":"):
            return Endpoint("tcp", host=host, port=_validated_port(rest[1:], value))
        if rest:
            raise ValueError(f"invalid endpoint: {value!r}")
        return Endpoint("tcp", host=host, port=DEFAULT_TCP_PORT)

    colon_count = value.count(":")
    if colon_count >= 2:
        # Bare IPv6 without brackets or port; url() re-brackets it.
        return Endpoint("tcp", host=value, port=DEFAULT_TCP_PORT)
    if colon_count == 1:
        host, _, port_str = value.rpartition(":")
        if not host:
            raise ValueError(f"missing host in endpoint: {value!r}")
        return Endpoint("tcp", host=host, port=_validated_port(port_str, value))

    return Endpoint("tcp", host=value, port=DEFAULT_TCP_PORT)
