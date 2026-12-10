from dataclasses import dataclass
from datetime import date
from typing import Any, cast

import pytest

from git_analytics.client import HttpStatsProvider, ProviderError
from git_analytics.endpoints import Endpoint
from git_analytics.entities import AnalyticsResult
from git_analytics.server import create_tcp_server, create_uds_server, running_servers
from git_analytics.web_app import create_json_app


@dataclass
class Summary(AnalyticsResult):
    total_number_commit: int = 7


class RecordingEngine:
    def __init__(self) -> None:
        self.calls: list = []

    def run(self, start_date=None, stop_date=None):
        self.calls.append((start_date, stop_date))
        return {"commits_summary": Summary()}


def make_app(engine=None):
    return create_json_app(cast(Any, engine or RecordingEngine()))


@pytest.fixture
def uds_provider(tmp_path):
    socket_path = tmp_path / "ga.sock"
    server = create_uds_server(make_app(), str(socket_path))
    with running_servers([server]):
        yield HttpStatsProvider(Endpoint("uds", path=str(socket_path)))


@pytest.fixture
def tcp_provider():
    server = create_tcp_server(make_app(), "127.0.0.1", 0)
    with running_servers([server]):
        yield HttpStatsProvider(Endpoint("tcp", host="127.0.0.1", port=server.server_address[1]))


def test_fetch_over_uds(uds_provider):
    payload = uds_provider.fetch(date(2025, 1, 1), date(2025, 5, 1))

    assert payload["commits_summary"] == {"total_number_commit": 7}


def test_fetch_over_tcp(tcp_provider):
    payload = tcp_provider.fetch(None, None)

    assert payload["commits_summary"] == {"total_number_commit": 7}


def test_fetch_forwards_dates():
    engine = RecordingEngine()
    server = create_tcp_server(make_app(engine), "127.0.0.1", 0)

    with running_servers([server]):
        provider = HttpStatsProvider(Endpoint("tcp", host="127.0.0.1", port=server.server_address[1]))
        provider.fetch(date(2025, 1, 1), date(2025, 5, 1))

    assert engine.calls == [(date(2025, 1, 1), date(2025, 5, 1))]


def test_fetch_forwards_no_bounds_for_all_time():
    engine = RecordingEngine()
    server = create_tcp_server(make_app(engine), "127.0.0.1", 0)

    with running_servers([server]):
        provider = HttpStatsProvider(Endpoint("tcp", host="127.0.0.1", port=server.server_address[1]))
        provider.fetch(None, None)

    assert engine.calls == [(None, None)]


def test_non_200_raises_provider_error(tmp_path):
    def not_found(environ, start_response):
        start_response("404 Not Found", [("Content-Type", "text/plain")])
        return [b"nope"]

    server = create_tcp_server(not_found, "127.0.0.1", 0)

    with running_servers([server]):
        provider = HttpStatsProvider(Endpoint("tcp", host="127.0.0.1", port=server.server_address[1]))
        with pytest.raises(ProviderError, match="HTTP 404"):
            provider.fetch(date(2025, 1, 1), date(2025, 5, 1))


def test_missing_uds_socket_raises_provider_error(tmp_path):
    provider = HttpStatsProvider(Endpoint("uds", path=str(tmp_path / "missing.sock")))

    with pytest.raises(ProviderError, match="cannot reach"):
        provider.fetch(None, None)


def test_invalid_json_raises_provider_error():
    def broken_app(environ, start_response):
        start_response("200 OK", [("Content-Type", "application/json")])
        return [b"not json"]

    server = create_tcp_server(broken_app, "127.0.0.1", 0)

    with running_servers([server]):
        provider = HttpStatsProvider(Endpoint("tcp", host="127.0.0.1", port=server.server_address[1]))
        with pytest.raises(ProviderError, match="invalid JSON"):
            provider.fetch(None, None)


def test_non_object_json_raises_provider_error():
    def list_app(environ, start_response):
        start_response("200 OK", [("Content-Type", "application/json")])
        return [b"[1, 2, 3]"]

    server = create_tcp_server(list_app, "127.0.0.1", 0)

    with running_servers([server]):
        provider = HttpStatsProvider(Endpoint("tcp", host="127.0.0.1", port=server.server_address[1]))
        with pytest.raises(ProviderError, match="unexpected JSON"):
            provider.fetch(None, None)


def test_fetch_maps_http_exceptions_to_provider_error(monkeypatch):
    import http.client as http_client

    from git_analytics import client as client_module
    from git_analytics.endpoints import Endpoint

    class BrokenConnection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            raise http_client.BadStatusLine("garbage")

        def close(self):
            pass

    monkeypatch.setattr(client_module, "UnixHTTPConnection", BrokenConnection)
    provider = HttpStatsProvider(Endpoint("uds", path="/nonexistent.sock"))

    with pytest.raises(ProviderError, match="cannot reach"):
        provider.fetch(None, None)


def test_fetch_rejects_oversized_responses(monkeypatch):
    from git_analytics import client as client_module
    from git_analytics.endpoints import Endpoint

    class HugeResponse:
        status = 200
        reason = "OK"

        def read(self, amt=-1):
            return b"x" * (client_module._MAX_RESPONSE_BYTES + 1)

    class HugeConnection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return HugeResponse()

        def close(self):
            pass

    monkeypatch.setattr(client_module, "UnixHTTPConnection", HugeConnection)
    provider = HttpStatsProvider(Endpoint("uds", path="/nonexistent.sock"))

    with pytest.raises(ProviderError, match="oversized"):
        provider.fetch(None, None)
