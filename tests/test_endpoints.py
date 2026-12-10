import os

import pytest

from git_analytics.endpoints import DEFAULT_TCP_PORT, Endpoint, default_uds_path, parse_endpoint


def test_default_uds_path_uses_xdg_runtime_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))

    assert default_uds_path() == str(tmp_path / "git-analytics.sock")


def test_default_uds_path_falls_back_to_tmp(monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)

    assert default_uds_path() == f"/tmp/git-analytics-{os.getuid()}.sock"


def test_default_uds_path_ignores_missing_runtime_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "missing"))

    assert default_uds_path() == f"/tmp/git-analytics-{os.getuid()}.sock"


def test_parse_endpoint_without_value_uses_default_socket(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))

    assert parse_endpoint(None) == Endpoint("uds", path=str(tmp_path / "git-analytics.sock"))
    assert parse_endpoint("") == Endpoint("uds", path=str(tmp_path / "git-analytics.sock"))


@pytest.mark.parametrize(
    "value, expected",
    [
        ("http://example.com:9000", Endpoint("tcp", host="example.com", port=9000)),
        ("http://example.com", Endpoint("tcp", host="example.com", port=8000)),
        ("http://example.com/", Endpoint("tcp", host="example.com", port=8000)),
        ("example.com:9000", Endpoint("tcp", host="example.com", port=9000)),
        ("example.com", Endpoint("tcp", host="example.com", port=8000)),
    ],
)
def test_parse_tcp_endpoints(value, expected):
    assert parse_endpoint(value) == expected


@pytest.mark.parametrize(
    "value, expected_path",
    [
        ("unix:///tmp/ga.sock", "/tmp/ga.sock"),
        ("unix:/tmp/ga.sock", "/tmp/ga.sock"),
        ("/tmp/ga.sock", "/tmp/ga.sock"),
        ("./ga.sock", "./ga.sock"),
        ("../ga.sock", "../ga.sock"),
    ],
)
def test_parse_uds_endpoints(value, expected_path):
    assert parse_endpoint(value) == Endpoint("uds", path=expected_path)


@pytest.mark.parametrize("value", ["https://example.com", "wss://example.com"])
def test_parse_rejects_non_http_schemes(value):
    with pytest.raises(ValueError, match="only http"):
        parse_endpoint(value)


@pytest.mark.parametrize("value", ["http://", "unix://", "unix:", ":8000", "host:abc"])
def test_parse_rejects_malformed_endpoints(value):
    with pytest.raises(ValueError):
        parse_endpoint(value)


def test_endpoint_url_and_display():
    assert Endpoint("uds", path="/tmp/ga.sock").url() == "unix:///tmp/ga.sock"
    assert Endpoint("tcp", host="127.0.0.1", port=8000).display() == "http://127.0.0.1:8000"


def test_ipv6_endpoints_round_trip():
    http_ep = parse_endpoint("http://[::1]:9000")
    assert http_ep.host == "::1"
    assert http_ep.port == 9000
    assert http_ep.url() == "http://[::1]:9000"

    bare = parse_endpoint("[::1]:9000")
    assert bare == http_ep

    bare_no_port = parse_endpoint("::1")
    assert bare_no_port.host == "::1"
    assert bare_no_port.port == DEFAULT_TCP_PORT
    assert bare_no_port.url() == "http://[::1]:8000"


def test_scheme_handling_is_case_insensitive_and_restrictive():
    assert parse_endpoint("HTTP://Example.COM:1234").host == "example.com"

    for value in ("HTTPS://example.com", "Ws://example.com", "ftp://example.com"):
        with pytest.raises(ValueError, match="endpoint"):
            parse_endpoint(value)


def test_ports_are_range_checked():
    for value in ("example.com:0", "example.com:-1", "example.com:99999", "http://example.com:0"):
        with pytest.raises(ValueError, match="invalid port"):
            parse_endpoint(value)


def test_http_url_components_are_rejected():
    for value in (
        "http://user@example.com:8000",
        "http://example.com:8000/prefix",
        "http://example.com:8000?x=1",
        "http://example.com:8000#frag",
    ):
        with pytest.raises(ValueError):
            parse_endpoint(value)


def test_unix_url_host_rules_and_bare_sock_paths():
    assert parse_endpoint("unix://localhost/tmp/ga.sock").path == "/tmp/ga.sock"
    with pytest.raises(ValueError, match="host is not supported"):
        parse_endpoint("unix://evilhost/tmp/ga.sock")
    assert parse_endpoint("ga.sock").kind == "uds"
    assert parse_endpoint("sockets/ga.sock").kind == "uds"
