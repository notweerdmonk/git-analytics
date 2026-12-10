"""Command-line entry point and process orchestration.

Modes:

- no flags        local TUI: parent serves a JSON-only Unix socket, a forked
                  child runs the Textual client against it
- ``--server``    daemon: TCP browser UI + JSON and a JSON-only Unix socket
- ``--connect``   TUI client only, against an existing endpoint

The engine always lives in the serving process; the TUI is only ever an HTTP
client of ``GET /api/statistics``.
"""

import argparse
import os
import signal
import subprocess
import sys
import threading
import traceback
from importlib import metadata
from typing import List, Optional, Sequence

from git import InvalidGitRepositoryError, NoSuchPathError, Repo

from git_analytics.endpoints import (
    DEFAULT_TCP_HOST,
    DEFAULT_TCP_PORT,
    Endpoint,
    default_uds_path,
    parse_endpoint,
)
from git_analytics.engine import CommitAnalyticsEngine, FileAnalyticsEngine
from git_analytics.factory import build_engine
from git_analytics.server import (
    AnalysisWorker,
    ExtensionStatsHolder,
    QueuedEngine,
    create_tcp_server,
    create_uds_server,
    running_servers,
)
from git_analytics.web_app import create_json_app, create_web_app

_HAS_FORK = hasattr(os, "fork")


def _version() -> str:
    try:
        return metadata.version("git-analytics")
    except metadata.PackageNotFoundError:
        return "0.2.0"


def _port_type(value: str) -> int:
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid port value: {value!r}") from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"port out of range (0-65535): {value!r}")
    return port


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="git-analytics",
        description="Git repository analytics: local TUI, browser daemon, or remote TUI client.",
    )

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--server",
        "--serve",
        dest="server",
        action="store_true",
        help="run only the HTTP server (browser UI on TCP, JSON on TCP and a Unix socket)",
    )
    mode.add_argument(
        "--connect",
        nargs="?",
        const="",
        default=None,
        metavar="ENDPOINT",
        help=(
            "run only the TUI client against an existing server; "
            "ENDPOINT is http://host:port, unix:///path, a socket path, or host:port "
            "(default: the local Unix socket)"
        ),
    )

    parser.add_argument("--repo", default=None, help="repository path (default: $PATH_REPO or the cwd)")
    parser.add_argument("--host", default=None, help=f"TCP bind host (default: {DEFAULT_TCP_HOST})")
    parser.add_argument("--port", type=_port_type, default=None, help=f"TCP bind port (default: {DEFAULT_TCP_PORT})")
    parser.add_argument("--uds", default=None, metavar="PATH", help="Unix socket path (default: per-user path)")
    parser.add_argument("--no-uds", action="store_true", help="do not start the Unix socket listener (--server only)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {_version()}")

    return parser


def resolve_repo(args: argparse.Namespace) -> str:
    return args.repo or os.getenv("PATH_REPO", ".")


def load_tui():
    """Import the TUI lazily so server/connect paths stay Textual-free."""
    from git_analytics.tui.app import run_tui

    return run_tui


def run_connect(args: argparse.Namespace) -> int:
    try:
        endpoint = parse_endpoint(args.connect)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    load_tui()(endpoint)
    return 0


def _open_engine(repo_path: str) -> Optional[CommitAnalyticsEngine]:
    try:
        return build_engine(repo_path)
    except (InvalidGitRepositoryError, NoSuchPathError):
        print(f"Error: {repo_path} is not a git repository.", file=sys.stderr)
        return None


def _compute_extension_stats(holder: ExtensionStatsHolder, repo_path: str, quiet: bool = False) -> None:
    try:
        # Walk the real working tree, not the raw --repo argument: a ".git"
        # path would otherwise walk the repo internals, and a bare repo has
        # no working tree at all (correctly stays absent). (A subdirectory
        # --repo never reaches here: Repo() without parent search rejects
        # it in _open_engine first.)
        worktree = Repo(repo_path).working_tree_dir
        if worktree:
            holder.set(FileAnalyticsEngine(str(worktree)).run())
    except Exception as exc:  # noqa: BLE001 - absence is the designed degraded state
        # Local mode shares the terminal with the child TUI: stay quiet
        # there (the same hazard QuietWSGIRequestHandler exists for).
        if not quiet:
            print(f"Warning: extension stats unavailable: {exc}", file=sys.stderr)


def _close_servers(servers: List) -> None:
    for server in servers:
        try:
            server.server_close()
        except OSError:
            pass


def _allowed_hosts(bind_host: str) -> Optional[List[str]]:
    normalized = bind_host.strip().lower().strip("[]")
    if normalized in ("", "0.0.0.0", "::", "*"):
        # Wildcard bind: the Host header will be whatever address the
        # client used, which cannot be allowlisted ahead of time. The
        # operator asked for exposure (and gets the loud warning in
        # run_server); loopback rebinding protection only applies to
        # concrete binds. None means "no allowlist" in web_app.
        return None
    hosts = {normalized, "127.0.0.1", "localhost", "::1"}
    return sorted(hosts)


def run_server(args: argparse.Namespace) -> int:
    repo_path = resolve_repo(args)
    uds_path = args.uds or default_uds_path()
    host = args.host or DEFAULT_TCP_HOST
    port = args.port if args.port is not None else DEFAULT_TCP_PORT

    raw_engine = _open_engine(repo_path)
    if raw_engine is None:
        return 1

    worker = AnalysisWorker()
    worker.start()
    holder = ExtensionStatsHolder()
    engine = QueuedEngine(raw_engine, worker, holder)
    allowed_hosts = _allowed_hosts(host)
    # The walk is stateless and shares no Repo with the engine, so it runs
    # on its own thread: queued ahead of API jobs it would head-of-line
    # block the first statistics response (and wedge shutdown).
    threading.Thread(
        target=_compute_extension_stats, args=(holder, repo_path), name="extension-stats", daemon=True
    ).start()

    servers: List = []
    try:
        tcp_server = create_tcp_server(create_web_app(engine, allowed_hosts), host, port)
    except OSError as exc:
        worker.stop()
        print(f"Error: cannot bind {host}:{port}: {exc}", file=sys.stderr)
        return 1
    servers.append(tcp_server)
    if not args.no_uds:
        try:
            servers.append(create_uds_server(create_json_app(engine, allowed_hosts), uds_path))
        except OSError as exc:
            _close_servers(servers)
            worker.stop()
            print(f"Error: cannot bind unix socket {uds_path}: {exc}", file=sys.stderr)
            return 1
        except RuntimeError as exc:
            _close_servers(servers)
            worker.stop()
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if host.strip().lower().strip("[]") not in ("127.0.0.1", "localhost", "::1"):
        print(
            f"Warning: binding {host} exposes the unauthenticated API beyond this machine.",
            file=sys.stderr,
        )

    tcp_port = tcp_server.server_address[1]
    display_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    print(f"Browser UI: http://{display_host}:{tcp_port}/")
    if not args.no_uds:
        print(f"JSON API:   unix://{uds_path}")
    print("Press Ctrl+C to stop.")

    try:
        with running_servers(servers):
            _wait_for_stop()
    finally:
        worker.stop()
        print("Stopped.")

    return 0


def _wait_for_stop() -> None:
    stop = threading.Event()

    def handler(signum, frame) -> None:  # noqa: ARG001 - signal signature
        stop.set()

    previous = {}
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            previous[sig] = signal.signal(sig, handler)
        except (ValueError, OSError):  # not the main thread / unsupported
            pass

    try:
        stop.wait()
    finally:
        for sig, old in previous.items():
            try:
                signal.signal(sig, old)
            except (ValueError, OSError):
                pass


def run_local(args: argparse.Namespace) -> int:
    repo_path = resolve_repo(args)
    uds_path = args.uds or default_uds_path()

    raw_engine = _open_engine(repo_path)
    if raw_engine is None:
        return 1

    # Not started yet: in fork mode the child must not inherit live
    # threads (it only ever hosts the TUI). Both the analysis worker and
    # the extension-stats walk start in the parent after the fork.
    worker = AnalysisWorker()
    holder = ExtensionStatsHolder()
    engine = QueuedEngine(raw_engine, worker, holder)
    stats_thread = threading.Thread(
        target=_compute_extension_stats, args=(holder, repo_path, True), name="extension-stats", daemon=True
    )
    try:
        server = create_uds_server(create_json_app(engine, _allowed_hosts("127.0.0.1")), uds_path)
        server.quiet_errors = True
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Error: cannot bind {uds_path}: {exc}", file=sys.stderr)
        return 1

    endpoint = Endpoint("uds", path=uds_path)

    try:
        if _HAS_FORK:
            pid = os.fork()
            if pid == 0:
                _run_child_tui(server, endpoint)
            try:
                worker.start()
                stats_thread.start()
            except BaseException:
                # Never orphan the TUI or leave the socket bound: reap the
                # child and close the server before propagating. The outer
                # finally still stops the worker (safe before start).
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
                try:
                    os.waitpid(pid, 0)
                except OSError:
                    pass
                try:
                    server.server_close()
                except Exception:  # noqa: BLE001 - cleanup must not mask the real failure
                    pass
                raise
            return _wait_for_child(server, pid)

        worker.start()
        stats_thread.start()
        with running_servers([server]):
            return _spawn_tui(endpoint)
    finally:
        worker.stop()


def _run_child_tui(server, endpoint: Endpoint) -> None:
    code = 0
    try:
        # Close the inherited listening socket without unlinking the path:
        # the parent still owns and serves it.
        server.socket.close()
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        load_tui()(endpoint)
    except SystemExit as exc:
        code = int(exc.code or 0) if isinstance(exc.code, int) else 1
    except BaseException:
        traceback.print_exc()
        code = 1
    os._exit(code)


def _wait_for_child(server, pid: int) -> int:
    previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        with running_servers([server]):
            _, status = os.waitpid(pid, 0)
    finally:
        signal.signal(signal.SIGINT, previous)
    return _exit_code(os.waitstatus_to_exitcode(status))


def _exit_code(code: int) -> int:
    """Shell convention: signal deaths become 128 + signum, not negative."""
    return code if code >= 0 else 128 - code


def _spawn_tui(endpoint: Endpoint) -> int:
    return _exit_code(subprocess.call([sys.executable, "-m", "git_analytics", "--connect", endpoint.url()]))


def run(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.connect is not None:
        for name, value in (
            ("--repo", args.repo),
            ("--host", args.host),
            ("--port", args.port),
            ("--uds", args.uds),
        ):
            if value is not None:
                parser.error(f"{name} cannot be used with --connect")
        if args.no_uds:
            parser.error("--no-uds cannot be used with --connect")
        return run_connect(args)
    if args.server:
        return run_server(args)
    for name, value in (("--host", args.host), ("--port", args.port)):
        if value is not None:
            parser.error(f"{name} requires --server")
    if args.no_uds:
        parser.error("--no-uds requires --server")
    return run_local(args)


if __name__ == "__main__":
    raise SystemExit(run())
