"""AnalysisWorker + QueuedEngine: offloaded execution and threaded servers."""

import http.client
import threading
import time
from typing import Any, Dict, Optional

import pytest

from git_analytics.server import (
    AnalysisWorker,
    ExtensionStatsHolder,
    QueuedEngine,
    create_tcp_server,
    running_servers,
)
from git_analytics.web_app import create_web_app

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


def test_worker_stop_joins_after_queued_work():
    gate = threading.Event()
    w = AnalysisWorker()
    w.start()
    first = w.submit(lambda: gate.wait(10))
    second = w.submit(lambda: "second")

    stopper = threading.Thread(target=w.stop)
    stopper.start()
    time.sleep(0.1)
    assert stopper.is_alive()

    gate.set()
    stopper.join(timeout=5)
    assert not stopper.is_alive()
    assert second.result(timeout=5) == "second"
    assert first.result(timeout=5)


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
