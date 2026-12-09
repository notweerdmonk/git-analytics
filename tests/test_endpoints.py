import os

import pytest

from git_analytics.endpoints import Endpoint, default_uds_path, parse_endpoint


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
