"""AnalysisWorker + QueuedEngine: offloaded execution and threaded servers."""

import http.client
import socket
import threading
import time
from concurrent.futures import CancelledError
from typing import Any, Dict, Optional

import pytest

from git_analytics.server import (
    AnalysisWorker,
    ExtensionStatsHolder,
    QueuedEngine,
    create_tcp_server,
    create_uds_server,
    running_servers,
)
from git_analytics.web_app import create_json_app, create_web_app

MAIN_THREAD = threading.current_thread().name


class FakeEngine:
    def __init__(
        self,
        result: Optional[Dict[str, Any]] = None,
        gate: Optional[threading.Event] = None,
        error: Optional[Exception] = None,
    ) -> None:
        self.result: Dict[str, Any] = result if result is not None else {"additional_data": {"name_branch": "main"}}
        self.gate = gate
        self.error = error
        self.thread_names: list = []

    def run(self, start_date=None, stop_date=None):
        self.thread_names.append(threading.current_thread().name)
        if self.gate is not None:
            self.gate.wait(10)
        if self.error is not None:
            raise self.error
        return dict(self.result)


@pytest.fixture
def worker():
    w = AnalysisWorker()
    w.start()
    yield w
    w.stop()


def test_worker_runs_on_its_own_thread_and_returns_result(worker):
    def work() -> str:
        return threading.current_thread().name

    name = worker.submit(work).result(timeout=5)

    assert name == "analysis-worker"
    assert name != MAIN_THREAD


def test_worker_propagates_exceptions_to_the_future(worker):
    def boom() -> None:
        raise ValueError("kaboom")

    with pytest.raises(ValueError, match="kaboom"):
        worker.submit(boom).result(timeout=5)


def test_worker_executes_jobs_queued_before_start():
    w = AnalysisWorker()
    future = w.submit(lambda: 42)
    w.start()
    try:
        assert future.result(timeout=5) == 42
    finally:
        w.stop()


def test_worker_stop_cancels_queued_work_and_joins():
    gate = threading.Event()
    started = threading.Event()

    def occupy() -> bool:
        started.set()
        return gate.wait(10)

    w = AnalysisWorker()
    w.start()
    first = w.submit(occupy)
    assert started.wait(5)
    second = w.submit(lambda: "second")

    stopper = threading.Thread(target=w.stop)
    stopper.start()
    for _ in range(50):
        if second.cancelled():
            break
        time.sleep(0.1)
    assert second.cancelled()
    assert stopper.is_alive()

    gate.set()
    stopper.join(timeout=5)
    assert not stopper.is_alive()
    assert first.result(timeout=5)
    with pytest.raises(CancelledError):
        second.result(timeout=5)


def test_submit_after_stop_raises_instead_of_orphaning():
    w = AnalysisWorker()
    w.start()
    w.stop()
    with pytest.raises(RuntimeError, match="stopped"):
        w.submit(lambda: 1)


def test_stop_is_idempotent_and_start_after_stop_raises():
    w = AnalysisWorker()
    w.stop()
    w.stop()
    with pytest.raises(RuntimeError, match="stopped"):
        w.start()
    with pytest.raises(RuntimeError, match="stopped"):
        w.submit(lambda: 1)


def test_bounded_queue_rejects_overflow():
    gate = threading.Event()
    started = threading.Event()

    def occupy() -> bool:
        started.set()
        return gate.wait(10)

    w = AnalysisWorker()
    w.start()
    try:
        w.submit(occupy)
        assert started.wait(5)
        for _ in range(AnalysisWorker._QUEUE_MAXSIZE):
            w.submit(lambda: 1)
        with pytest.raises(RuntimeError, match="full"):
            w.submit(lambda: 1)
    finally:
        gate.set()
        w.stop()


def test_queued_engine_runs_on_worker_thread(worker):
    engine = FakeEngine()
    queued = QueuedEngine(engine, worker)  # type: ignore[arg-type]

    result = queued.run()

    assert engine.thread_names == ["analysis-worker"]
    assert result == {"additional_data": {"name_branch": "main"}}


def test_queued_engine_propagates_engine_errors(worker):
    queued = QueuedEngine(FakeEngine(error=RuntimeError("bad repo")), worker)  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="bad repo"):
        queued.run()


def test_queued_engine_merges_extension_stats_once_ready(worker):
    holder = ExtensionStatsHolder()
    fake = FakeEngine()
    queued = QueuedEngine(fake, worker, holder)  # type: ignore[arg-type]

    pending = queued.run()
    assert "extension_stats" not in pending["additional_data"]

    holder.set({".py": (10, 2)})
    ready = queued.run()
    assert ready["additional_data"]["extension_stats"] == {".py": (10, 2)}
    # The engine's own additional_data dict is not mutated by the merge.
    assert "extension_stats" not in fake.result["additional_data"]


def test_static_assets_serve_while_analysis_is_blocked(worker):
    gate = threading.Event()
    engine = QueuedEngine(FakeEngine(gate=gate), worker)  # type: ignore[arg-type]
    server = create_tcp_server(create_web_app(engine), "127.0.0.1", 0)
    port = server.server_address[1]

    results: Dict[str, Any] = {}

    def call_api() -> None:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/api/statistics")
        resp = conn.getresponse()
        results["status"] = resp.status
        results["body"] = resp.read()
        conn.close()

    with running_servers([server]):
        api_thread = threading.Thread(target=call_api)
        api_thread.start()
        time.sleep(0.3)
        assert api_thread.is_alive()

        started = time.perf_counter()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/index.html")
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        elapsed = time.perf_counter() - started

        assert resp.status == 200
        assert b"Git-Analytics" in body
        assert elapsed < 2

        gate.set()
        api_thread.join(timeout=10)

    assert results["status"] == 200
    assert b"additional_data" in results["body"]


def test_queued_engine_creates_additional_data_for_stats(worker):
    holder = ExtensionStatsHolder()
    holder.set({".py": (1, 0)})
    queued = QueuedEngine(FakeEngine(result={}), worker, holder)  # type: ignore[arg-type]

    assert queued.run()["additional_data"] == {"extension_stats": {".py": (1, 0)}}


def test_compute_extension_stats_logs_failure_and_stays_absent(monkeypatch, capsys):
    from git_analytics import main as main_module

    class Boom:
        def __init__(self, path):
            pass

        def run(self):
            raise OSError("nope")

    monkeypatch.setattr(main_module, "FileAnalyticsEngine", Boom)
    holder = ExtensionStatsHolder()

    main_module._compute_extension_stats(holder, "/anywhere")

    assert holder.get() is None
    assert "extension stats unavailable" in capsys.readouterr().err


def test_uds_server_answers_after_blocked_analysis(worker, tmp_path):
    gate = threading.Event()
    engine = QueuedEngine(FakeEngine(gate=gate), worker)  # type: ignore[arg-type]
    socket_path = tmp_path / "s.sock"
    server = create_uds_server(create_json_app(engine), str(socket_path))
    results: Dict[str, str] = {}

    def get(path: str) -> str:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(10)
            sock.connect(str(socket_path))
            sock.sendall(f"GET {path} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode())
            chunks = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks).decode(errors="replace")

    with running_servers([server]):
        thread = threading.Thread(target=lambda: results.update(body=get("/api/statistics")))
        thread.start()
        time.sleep(0.3)
        assert thread.is_alive()

        gate.set()
        thread.join(timeout=10)

    assert "200" in results["body"]
    assert "additional_data" in results["body"]
