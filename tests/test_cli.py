
import pytest
from git import Actor, Repo

from git_analytics import main

AUTHOR = Actor("Test", "test@example.com")


def make_repo(path):
    repo = Repo.init(path)
    repo.index.commit("initial", author=AUTHOR, committer=AUTHOR)
    return repo


def test_parser_defaults():
    args = main.build_parser().parse_args([])

    assert args.server is False
    assert args.connect is None
    assert args.repo is None
    # Host/port defaults resolve in run_server (None here so mode
    # validation can tell explicit values from defaults).
    assert args.host is None
    assert args.port is None
    assert args.uds is None
    assert args.no_uds is False


def test_serve_is_an_alias_for_server():
    assert main.build_parser().parse_args(["--serve"]).server is True


def test_bare_connect_uses_the_default_endpoint_marker():
    assert main.build_parser().parse_args(["--connect"]).connect == ""


def test_connect_and_server_are_mutually_exclusive():
    with pytest.raises(SystemExit) as exc:
        main.build_parser().parse_args(["--server", "--connect"])

    assert exc.value.code == 2


def test_version_flag_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main.run(["--version"])

    assert exc.value.code == 0
    assert "git-analytics" in capsys.readouterr().out


def test_resolve_repo_prefers_the_flag(monkeypatch):
    monkeypatch.setenv("PATH_REPO", "/from/env")
    args = main.build_parser().parse_args(["--repo", "/from/flag"])

    assert main.resolve_repo(args) == "/from/flag"


def test_resolve_repo_falls_back_to_env(monkeypatch):
    monkeypatch.setenv("PATH_REPO", "/from/env")

    assert main.resolve_repo(main.build_parser().parse_args([])) == "/from/env"


def test_resolve_repo_falls_back_to_cwd(monkeypatch):
    monkeypatch.delenv("PATH_REPO", raising=False)

    assert main.resolve_repo(main.build_parser().parse_args([])) == "."


def test_dispatch_connect(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "run_connect", lambda args: calls.append("connect") or 7)

    assert main.run(["--connect"]) == 7
    assert calls == ["connect"]


def test_dispatch_server(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "run_server", lambda args: calls.append("server") or 8)

    assert main.run(["--server"]) == 8
    assert calls == ["server"]


def test_dispatch_local(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "run_local", lambda args: calls.append("local") or 9)

    assert main.run([]) == 9
    assert calls == ["local"]


def test_connect_rejects_bad_endpoint(monkeypatch, capsys):
    monkeypatch.setattr(main, "load_tui", lambda: pytest.fail("TUI must not load"))

    assert main.run(["--connect", "https://example.com"]) == 2
    assert "only http://" in capsys.readouterr().err


def test_connect_passes_parsed_endpoint(monkeypatch):
    seen = []
    monkeypatch.setattr(main, "load_tui", lambda: lambda endpoint: seen.append(endpoint))

    assert main.run(["--connect", "example.com:9000"]) == 0
    assert seen[0].kind == "tcp"
    assert seen[0].host == "example.com"
    assert seen[0].port == 9000


def test_server_rejects_non_repository(monkeypatch, capsys):
    def explode(repo_path, include_file_stats=False):
        from git import InvalidGitRepositoryError

        raise InvalidGitRepositoryError(repo_path)

    monkeypatch.setattr(main, "build_engine", explode)

    assert main.run(["--server", "--repo", "/nope"]) == 1
    assert "/nope is not a git repository" in capsys.readouterr().err


def test_server_starts_both_listeners_and_cleans_up(monkeypatch, tmp_path, capsys):
    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    make_repo(repo_path)
    uds_path = tmp_path / "ga.sock"

    monkeypatch.setattr(main, "_wait_for_stop", lambda: None)

    assert main.run(["--server", "--repo", str(repo_path), "--port", "0", "--uds", str(uds_path)]) == 0

    out = capsys.readouterr().out
    assert "Browser UI: http://127.0.0.1:" in out
    assert f"JSON API:   unix://{uds_path}" in out
    assert not uds_path.exists()


def test_server_can_disable_uds(monkeypatch, tmp_path, capsys):
    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    make_repo(repo_path)
    uds_path = tmp_path / "ga.sock"

    monkeypatch.setattr(main, "_wait_for_stop", lambda: None)

    assert main.run(["--server", "--repo", str(repo_path), "--port", "0", "--uds", str(uds_path), "--no-uds"]) == 0

    out = capsys.readouterr().out
    assert "Browser UI" in out
    assert "JSON API" not in out
    assert not uds_path.exists()


def test_server_reports_live_socket(monkeypatch, tmp_path, capsys):
    from git_analytics.server import create_uds_server, running_servers
    from git_analytics.web_app import create_json_app

    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    make_repo(repo_path)
    uds_path = tmp_path / "ga.sock"

    class Engine:
        def run(self, start_date=None, stop_date=None):
            return {}

    other = create_uds_server(create_json_app(Engine()), str(uds_path))
    with running_servers([other]):
        assert main.run(["--server", "--repo", str(repo_path), "--port", "0", "--uds", str(uds_path)]) == 1

    assert "another git-analytics server" in capsys.readouterr().err


def test_server_reports_port_conflict(monkeypatch, tmp_path, capsys):
    import socket

    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    make_repo(repo_path)

    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]

        assert main.run(["--server", "--repo", str(repo_path), "--port", str(port), "--no-uds"]) == 1

    assert f"cannot bind 127.0.0.1:{port}" in capsys.readouterr().err


def test_version_falls_back_without_metadata(monkeypatch):
    from importlib import metadata

    def missing(name):
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", missing)

    assert main._version() == "0.2.0"
