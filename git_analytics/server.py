"""HTTP server plumbing shared by the daemon and the local parent.

The TCP listener uses stdlib ``wsgiref`` unchanged. The Unix-socket listener
uses a small adapter around ``socketserver.UnixStreamServer`` that supplies the
pieces ``wsgiref`` expects from an ``HTTPServer``: ``base_environ``,
``get_app()``/``set_app()``, and a tuple ``client_address``.
"""

import os
import socket
import socketserver
import stat
import threading
from contextlib import contextmanager
from datetime import date
from typing import Dict, Iterable, Iterator, List, Optional
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from git_analytics.engine import CommitAnalyticsEngine
from git_analytics.entities import AnalyticsResult


class LockedEngine:
    """Serialize ``run()`` calls from concurrent listeners.

    GitPython's ``Repo`` is not safe for two threads iterating at once, and the
    daemon can receive a browser request and a TUI request simultaneously.
    """

    def __init__(self, engine: CommitAnalyticsEngine) -> None:
        self._engine = engine
        self._lock = threading.Lock()

    def run(
        self,
        start_date: Optional[date] = None,
        stop_date: Optional[date] = None,
    ) -> Dict[str, AnalyticsResult]:
        with self._lock:
            return self._engine.run(start_date=start_date, stop_date=stop_date)


class QuietWSGIRequestHandler(WSGIRequestHandler):
    """Silence per-request logs.

    The local TUI shares the terminal with the parent server, so a log line
    would corrupt the screen. The daemon prints a banner instead of relying on
    access logs.
    """

    def log_message(self, format: str, *args) -> None:
        pass


class UnixWSGIServer(socketserver.UnixStreamServer):
    """``wsgiref``-compatible server on an ``AF_UNIX`` socket."""

    def __init__(self, socket_path: str, app) -> None:
        super().__init__(socket_path, QuietWSGIRequestHandler)
        self.base_environ = {
            "GATEWAY_INTERFACE": "CGI/1.1",
            "SERVER_NAME": "localhost",
            "SERVER_PORT": "0",
            "REMOTE_HOST": "",
            "SCRIPT_NAME": "",
            "CONTENT_LENGTH": "",
        }
        self.set_app(app)

    def get_request(self):
        # UnixStreamServer returns an empty string as the peer address;
        # WSGIRequestHandler indexes client_address[0], so give it a tuple.
        connection, _ = super().get_request()
        return connection, ("unix", 0)

    def get_app(self):
        return self.application

    def set_app(self, application) -> None:
        self.application = application

    def server_close(self) -> None:
        path = str(self.server_address)
        super().server_close()
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass


def prepare_uds_path(path: str) -> None:
    """Clear a stale socket, or refuse if another server is live."""
    if not os.path.exists(path):
        return

    if not stat.S_ISSOCK(os.stat(path).st_mode):
        raise RuntimeError(f"{path} exists and is not a socket")

    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        probe.settimeout(0.2)
        probe.connect(path)
    except OSError:
        os.unlink(path)
    else:
        raise RuntimeError(f"another git-analytics server is listening on {path}")
    finally:
        probe.close()


def create_tcp_server(app, host: str, port: int) -> WSGIServer:
    return make_server(host, port, app, server_class=WSGIServer, handler_class=QuietWSGIRequestHandler)


def create_uds_server(app, path: str) -> UnixWSGIServer:
    prepare_uds_path(path)
    server = UnixWSGIServer(path, app)
    os.chmod(path, 0o600)
    return server


@contextmanager
def running_servers(servers: Iterable) -> Iterator[List]:
    """Serve every server in its own daemon thread, then shut them all down."""
    server_list = list(servers)
    threads = [threading.Thread(target=server.serve_forever, daemon=True) for server in server_list]
    for thread in threads:
        thread.start()
    try:
        yield server_list
    finally:
        for server in server_list:
            server.shutdown()
        for thread in threads:
            thread.join()
        for server in server_list:
            server.server_close()
