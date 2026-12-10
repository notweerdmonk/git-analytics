import json
import threading
import time
from typing import Any, cast

from git import InvalidGitRepositoryError

from git_analytics import main
from git_analytics.endpoints import Endpoint
from git_analytics.server import create_uds_server, running_servers
from git_analytics.web_app import create_json_app


class FakeEngine:
    def run(self, start_date=None, stop_date=None):
        return {}


def local_args(tmp_path, *extra):
    return main.build_parser().parse_args(["--uds", str(tmp_path / "ga.sock"), *extra])


def test_local_runs_tui_against_the_parent_socket(monkeypatch, tmp_path):
    marker = tmp_path / "endpoint.txt"
    monkeypatch.setattr(main, "build_engine", lambda repo_path, include_file_stats=False: FakeEngine())

    def fake_tui(endpoint):
        marker.write_text(endpoint.url(), encoding="utf-8")

    monkeypatch.setattr(main, "load_tui", lambda: fake_tui)

    assert main.run_local(local_args(tmp_path)) == 0

    assert marker.read_text(encoding="utf-8") == f"unix://{tmp_path / 'ga.sock'}"
    assert not (tmp_path / "ga.sock").exists()


def test_local_propagates_child_exit_code(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "build_engine", lambda repo_path, include_file_stats=False: FakeEngine())

    def fake_tui(endpoint):
        raise SystemExit(3)

    monkeypatch.setattr(main, "load_tui", lambda: fake_tui)

    assert main.run_local(local_args(tmp_path)) == 3


def test_local_rejects_non_repository(monkeypatch, tmp_path, capsys):
    def explode(repo_path, include_file_stats=False):
        raise InvalidGitRepositoryError(repo_path)

    monkeypatch.setattr(main, "build_engine", explode)

    assert main.run_local(local_args(tmp_path)) == 1
    assert "is not a git repository" in capsys.readouterr().err
    assert not (tmp_path / "ga.sock").exists()


def test_local_refuses_a_live_socket(monkeypatch, tmp_path, capsys):
    socket_path = tmp_path / "ga.sock"
    monkeypatch.setattr(main, "build_engine", lambda repo_path, include_file_stats=False: FakeEngine())

    other = create_uds_server(create_json_app(cast(Any, FakeEngine())), str(socket_path))
    with running_servers([other]):
        assert main.run_local(local_args(tmp_path)) == 1

    assert "another git-analytics server" in capsys.readouterr().err


def test_local_spawn_fallback_uses_connect(monkeypatch, tmp_path):
    socket_path = tmp_path / "ga.sock"
    seen = []
    monkeypatch.setattr(main, "build_engine", lambda repo_path, include_file_stats=False: FakeEngine())
    monkeypatch.setattr(main, "_HAS_FORK", False)
    monkeypatch.setattr(main, "_spawn_tui", lambda endpoint: seen.append(endpoint) or 4)

    assert main.run_local(local_args(tmp_path)) == 4

    assert seen == [Endpoint("uds", path=str(socket_path))]
    assert not socket_path.exists()


def test_local_schedules_extension_stats_quietly(monkeypatch, tmp_path):
    seen: dict = {}

    def fake_compute(holder, repo_path, quiet=False):
        seen["thread"] = threading.current_thread().name
        seen["quiet"] = quiet
        holder.set({".py": (2, 40)})

    monkeypatch.setattr(main, "_compute_extension_stats", fake_compute)
    monkeypatch.setattr(main, "build_engine", lambda repo_path, include_file_stats=False: FakeEngine())

    def fake_tui(endpoint):
        from git_analytics.client import HttpStatsProvider

        provider = HttpStatsProvider(endpoint)
        for _ in range(50):
            payload = provider.fetch(None, None)
            if "extension_stats" in payload.get("additional_data", {}):
                (tmp_path / "payload.json").write_text(
                    json.dumps(payload["additional_data"]["extension_stats"]),
                    encoding="utf-8",
                )
                return
            time.sleep(0.1)

    monkeypatch.setattr(main, "load_tui", lambda: fake_tui)

    assert main.run_local(local_args(tmp_path)) == 0
    assert seen["thread"] == "extension-stats"
    assert seen["quiet"] is True
    payload_file = tmp_path / "payload.json"
    assert payload_file.exists(), "child TUI never saw extension_stats in the payload"
    assert json.loads(payload_file.read_text(encoding="utf-8")) == {".py": [2, 40]}
