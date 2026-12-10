"""HTTP server plumbing shared by the daemon and the local parent.

The TCP listener uses stdlib ``wsgiref`` unchanged. The Unix-socket listener
uses a small adapter around ``socketserver.UnixStreamServer`` that supplies the
pieces ``wsgiref`` expects from an ``HTTPServer``: ``base_environ``,
``get_app()``/``set_app()``, and a tuple ``client_address``.
"""

import os
import queue
import socket
import socketserver
import stat
import threading
import time
from concurrent.futures import CancelledError, Future
from contextlib import contextmanager
from datetime import date
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple, TypeVar, cast
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from git_analytics.engine import CommitAnalyticsEngine
from git_analytics.entities import AnalyticsResult

T = TypeVar("T")


class AnalysisUnavailable(RuntimeError):
    """The worker cannot accept work (stopped or queue full)."""


class AnalysisWorker:
    """Single background thread that owns all engine execution.

    HTTP handler threads enqueue callables and wait on futures, so the
    accept loops and static assets stay responsive during a slow analysis
    and engine calls serialize by construction (this thread is their only
    caller; GitPython's ``Repo`` is not safe for concurrent iteration).

    The queue is bounded: ``submit`` raises when full or after ``stop()``,
    never blocking or orphaning a waiter. ``stop()`` cancels everything it
    can dequeue (a job the worker takes concurrently may still run to
    completion, or be abandoned as a daemon after the join timeout) so
    shutdown and error exits cannot hang on stale backlog.
    """

    _QUEUE_MAXSIZE = 64
    _STOP_JOIN_TIMEOUT = 10.0

    def __init__(self) -> None:
        self._queue: "queue.Queue[Optional[Tuple[Callable[[], Any], Future[Any]]]]" = queue.Queue(
            maxsize=self._QUEUE_MAXSIZE
        )
        self._thread = threading.Thread(target=self._run, name="analysis-worker", daemon=True)
        self._lock = threading.Lock()
        self._state = "new"  # new -> running -> stopped
        self._stop_complete = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._state == "stopped":
                raise AnalysisUnavailable("analysis worker is stopped")
            if self._state == "running":
                return
            self._thread.start()
            self._state = "running"

    def submit(self, work: Callable[[], T]) -> Future[T]:
        with self._lock:
            if self._state == "stopped":
                raise AnalysisUnavailable("analysis worker is stopped")
            future: Future[T] = Future()
            try:
                self._queue.put_nowait((work, future))
            except queue.Full:
                raise AnalysisUnavailable("analysis queue is full") from None
            return future

    def stop(self) -> None:
        if threading.current_thread() is self._thread:
            # Called from inside a job: joining ourselves would deadlock.
            # Mark stopped, cancel the backlog so the sentinel fits, bail.
            with self._lock:
                self._state = "stopped"
            self._drain_cancelled()
            try:
                self._queue.put_nowait(None)
            except queue.Full:  # pragma: no cover - drained above
                pass
            self._stop_complete.set()
            return
        with self._lock:
            if self._state == "stopped":
                already_stopping = True
                was_started = False
            else:
                already_stopping = False
                self._state = "stopped"
                was_started = self._thread.is_alive()
        if already_stopping:
            # A concurrent stop owns the drain/join; wait for it to finish
            # (its join may time out and abandon a still-running job, but
            # the sentinel is already queued and the worker exits after it).
            self._stop_complete.wait()
            return
        try:
            self._drain_cancelled()
            try:
                self._queue.put_nowait(None)
            except queue.Full:  # pragma: no cover - drained above; belt and braces
                pass
            if was_started:
                self._thread.join(timeout=self._STOP_JOIN_TIMEOUT)
        finally:
            self._stop_complete.set()

    def _drain_cancelled(self) -> None:
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                return
            if item is not None:
                item[1].cancel()

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            work, future = item
            if not future.set_running_or_notify_cancel():
                continue
            try:
                future.set_result(work())
            except BaseException as exc:  # noqa: BLE001 - delivered to the waiter
                future.set_exception(exc)


class ExtensionStatsHolder:
    """Thread-safe holder for asynchronously computed extension stats.

    ``None`` means "not ready (or failed)" — payloads then simply omit the
    ``extension_stats`` key, which every consumer treats as absence.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._value: Optional[Dict[str, Tuple[int, int]]] = None

    def set(self, value: Dict[str, Tuple[int, int]]) -> None:
        with self._lock:
            self._value = value

    def get(self) -> Optional[Dict[str, Tuple[int, int]]]:
        with self._lock:
            return self._value


class QueuedEngine:
    """``StatsEngine`` facade running the engine on an ``AnalysisWorker``.

    Merges asynchronously computed ``extension_stats`` into the payload
    once the holder has a value; the key is absent while pending. The
    engine's own ``additional_data`` dict is never mutated.
    """

    def __init__(
        self,
        engine: CommitAnalyticsEngine,
        worker: AnalysisWorker,
        extension_stats: Optional[ExtensionStatsHolder] = None,
    ) -> None:
        self._engine = engine
        self._worker = worker
        self._extension_stats = extension_stats

    def run(
        self,
        start_date: Optional[date] = None,
        stop_date: Optional[date] = None,
    ) -> Dict[str, AnalyticsResult]:
        future = self._worker.submit(
            lambda: self._engine.run(start_date=start_date, stop_date=stop_date)
        )
        try:
            result = future.result()
        except CancelledError as exc:
            raise AnalysisUnavailable("analysis cancelled (worker stopping)") from exc
        stats = self._extension_stats.get() if self._extension_stats is not None else None
        if stats is not None:
            merged = dict(result.get("additional_data") or {})
            merged["extension_stats"] = dict(stats)
            merged_result = dict(result)
            merged_result["additional_data"] = cast(AnalyticsResult, merged)
            result = merged_result
        return result


class QuietWSGIRequestHandler(WSGIRequestHandler):
    """Silence per-request logs.

    The local TUI shares the terminal with the parent server, so a log line
    would corrupt the screen. The daemon prints a banner instead of relying on
    access logs.
    """

    # Bound slow-loris style stalls: socketserver applies this as the
    # per-operation timeout on accepted connections.
    timeout = 60.0

    def log_message(self, format: str, *args) -> None:
        pass


class _QuietErrorServer:
    """Suppress socketserver tracebacks when ``quiet_errors`` is set.

    Handler-thread exceptions otherwise print full tracebacks to stderr,
    which corrupts the local TUI screen. Daemon mode keeps the default
    (traceback) for diagnosability.
    """

    quiet_errors = False

    def handle_error(self, request, client_address):  # noqa: ANN001 - socketserver signature
        if not self.quiet_errors:
            super().handle_error(request, client_address)  # type: ignore[misc]


class ThreadingWSGIServer(_QuietErrorServer, socketserver.ThreadingMixIn, WSGIServer):
    """Thread-per-request WSGI server (stdlib ``WSGIServer`` is serial)."""

    daemon_threads = True


class UnixWSGIServer(_QuietErrorServer, socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """``wsgiref``-compatible server on an ``AF_UNIX`` socket."""

    daemon_threads = True

    def __init__(self, socket_path: str, app) -> None:
        super().__init__(socket_path, QuietWSGIRequestHandler)
        bound = os.stat(socket_path)
        self._socket_identity = (bound.st_dev, bound.st_ino)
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
            current = os.stat(path)
        except FileNotFoundError:
            return
        # Only unlink if the path still names *our* socket: a successor
        # server may have rebound the same path meanwhile.
        if (current.st_dev, current.st_ino) == self._socket_identity:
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

    for _attempt in range(5):
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            probe.settimeout(0.2)
            probe.connect(path)
        except OSError:
            probe.close()
            time.sleep(0.1)
            continue
        probe.close()
        raise RuntimeError(f"another git-analytics server is listening on {path}")
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass  # a third party removed it mid-probe; bind will recreate it


def create_tcp_server(app, host: str, port: int) -> ThreadingWSGIServer:
    return make_server(host, port, app, server_class=ThreadingWSGIServer, handler_class=QuietWSGIRequestHandler)


def create_uds_server(app, path: str) -> UnixWSGIServer:
    prepare_uds_path(path)
    previous_umask = os.umask(0o177)
    try:
        server = UnixWSGIServer(path, app)
    finally:
        os.umask(previous_umask)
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
