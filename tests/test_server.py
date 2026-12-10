import http.client
import os
import socket
import stat
import threading
import time
from dataclasses import dataclass
from typing import Any, cast

import pytest
from falcon import testing  # type: ignore

from git_analytics.entities import AnalyticsResult
from git_analytics.server import (
    create_tcp_server,
    create_uds_server,
    prepare_uds_path,
    running_servers,
)
from git_analytics.web_app import create_json_app


class RecordingEngine:
    """Duck-typed engine that detects overlapping ``run`` calls."""

    def __init__(self) -> None:
        self.active = 0
        self.peak = 0
        self.calls: list = []
        self._lock = threading.Lock()

    def run(self, start_date=None, stop_date=None):
        with self._lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        time.sleep(0.02)
        with self._lock:
            self.active -= 1
            self.calls.append((start_date, stop_date))
        return {}


@dataclass
class Summary(AnalyticsResult):
    total_number_commit: int = 7


class StaticEngine:
    def __init__(self) -> None:
        self.calls: list = []

    def run(self, start_date=None, stop_date=None):
        self.calls.append((start_date, stop_date))
        return {"commits_summary": Summary()}


@pytest.fixture
def json_client():
    return testing.TestClient(create_json_app(cast(Any, StaticEngine())))


def test_json_app_serves_statistics(json_client):
    response = json_client.simulate_get("/api/statistics")

    assert response.status_code == 200
    assert response.json["commits_summary"] == {"total_number_commit": 7}


def test_json_app_serves_no_static_index(json_client):
    assert json_client.simulate_get("/").status_code == 404


def test_json_app_rejects_invalid_dates(json_client):
    response = json_client.simulate_get("/api/statistics", params={"start_date": "not-a-date"})

    assert response.status_code == 400


def _json_app():
    return create_json_app(cast(Any, StaticEngine()))


def _uds_get(path, target):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(5)
        sock.connect(str(path))
        sock.sendall(f"GET {target} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode("ascii"))
        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
    return b"".join(chunks)


def test_uds_server_serves_json(tmp_path):
    socket_path = tmp_path / "ga.sock"
    server = create_uds_server(_json_app(), str(socket_path))

    with running_servers([server]):
        response = _uds_get(socket_path, "/api/statistics")

    assert b"200 OK" in response
    assert b'"total_number_commit": 7' in response


def test_uds_server_is_json_only(tmp_path):
    socket_path = tmp_path / "ga.sock"
    server = create_uds_server(_json_app(), str(socket_path))

    with running_servers([server]):
        response = _uds_get(socket_path, "/")

    assert b"404 Not Found" in response


def test_uds_socket_is_private_and_removed_on_close(tmp_path):
    socket_path = tmp_path / "ga.sock"
    server = create_uds_server(_json_app(), str(socket_path))

    assert stat.S_IMODE(os.stat(socket_path).st_mode) == 0o600

    with running_servers([]):
        pass
    server.server_close()

    assert not socket_path.exists()


def test_tcp_server_serves_json():
    server = create_tcp_server(_json_app(), "127.0.0.1", 0)
    port = server.server_address[1]

    with running_servers([server]):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        connection.request("GET", "/api/statistics")
        response = connection.getresponse()
        body = response.read()
        connection.close()

    assert response.status == 200
    assert b'"total_number_commit": 7' in body


def test_prepare_uds_path_replaces_a_stale_socket(tmp_path):
    socket_path = tmp_path / "ga.sock"
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(str(socket_path))
    stale.close()

    assert socket_path.exists()

    prepare_uds_path(str(socket_path))

    assert not socket_path.exists()


def test_prepare_uds_path_refuses_a_live_server(tmp_path):
    socket_path = tmp_path / "ga.sock"
    server = create_uds_server(_json_app(), str(socket_path))

    with running_servers([server]):
        with pytest.raises(RuntimeError, match="another git-analytics server"):
            prepare_uds_path(str(socket_path))


def test_prepare_uds_path_refuses_a_regular_file(tmp_path):
    path = tmp_path / "not-a-socket"
    path.write_text("keep me", encoding="utf-8")

    with pytest.raises(RuntimeError, match="not a socket"):
        prepare_uds_path(str(path))

    assert path.read_text(encoding="utf-8") == "keep me"


def test_request_logs_are_quiet(tmp_path, capfd):
    socket_path = tmp_path / "ga.sock"
    server = create_uds_server(_json_app(), str(socket_path))

    with running_servers([server]):
        _uds_get(socket_path, "/api/statistics")

    captured = capfd.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_host_allowlist_admits_configured_and_loopback_hosts_only():
    from git_analytics.main import _allowed_hosts

    client = testing.TestClient(create_json_app(cast(Any, StaticEngine()), _allowed_hosts("127.0.0.1")))

    assert client.simulate_get("/api/statistics", headers={"Host": "127.0.0.1:8000"}).status_code == 200
    assert client.simulate_get("/api/statistics", headers={"Host": "localhost:8000"}).status_code == 200
    assert client.simulate_get("/api/statistics", headers={"Host": "evil.example.com"}).status_code == 403


def test_wildcard_bind_has_no_host_allowlist():
    from git_analytics.main import _allowed_hosts

    assert _allowed_hosts("0.0.0.0") is None
    assert _allowed_hosts("::") is None
    assert _allowed_hosts("192.168.1.5") == ["127.0.0.1", "192.168.1.5", "::1", "localhost"]

    client = testing.TestClient(create_json_app(cast(Any, StaticEngine()), _allowed_hosts("0.0.0.0")))
    assert client.simulate_get("/api/statistics", headers={"Host": "192.168.1.5:8000"}).status_code == 200


def test_responses_carry_nosniff():
    client = testing.TestClient(create_json_app(cast(Any, StaticEngine())))

    result = client.simulate_get("/api/statistics")

    assert result.headers["x-content-type-options"] == "nosniff"


def test_quiet_errors_suppresses_handler_tracebacks():
    server = create_tcp_server(create_json_app(cast(Any, StaticEngine())), "127.0.0.1", 0)
    try:
        server.quiet_errors = True
        assert server.handle_error(object(), ("127.0.0.1", 0)) is None
    finally:
        server.server_close()


def test_uds_server_close_does_not_unlink_a_successor_socket(tmp_path):
    socket_path = tmp_path / "ga.sock"
    server = create_uds_server(create_json_app(cast(Any, StaticEngine())), str(socket_path))
    try:
        # A successor rebinds the same path: our close must leave it alone.
        socket_path.unlink()
        socket_path.write_text("successor", encoding="utf-8")

        server.server_close()

        assert socket_path.read_text(encoding="utf-8") == "successor"
    finally:
        socket_path.unlink(missing_ok=True)

