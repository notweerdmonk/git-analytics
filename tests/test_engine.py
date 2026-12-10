import os
from datetime import date
from pathlib import Path

import freezegun

from git_analytics.engine import CommitAnalyticsEngine, FileAnalyticsEngine
from tests.fakes import FAKE_COMMITS, FakeAnalyzer, FakeCommitSource


def test_number_of_calls_without_start_and_stop_date():
    source = FakeCommitSource(FAKE_COMMITS)
    engine = CommitAnalyticsEngine(source=source, analyzers_factory=lambda: [FakeAnalyzer()])

    number_of_calls = engine.run()["fake_analyzer"]

    assert len(number_of_calls.list_sha) == 40


@freezegun.freeze_time("2025-07-02 00:05:00.000000")
def test_number_of_calls_with_start_date():
    source = FakeCommitSource(FAKE_COMMITS)
    engine = CommitAnalyticsEngine(source=source, analyzers_factory=lambda: [FakeAnalyzer()])

    start_date = date(2025, 6, 24)
    result = engine.run(start_date=start_date)["fake_analyzer"]

    assert len(result.list_sha) == 6


@freezegun.freeze_time("2025-07-02 00:05:00.000000")
def test_number_of_calls_with_stop_date():
    source = FakeCommitSource(FAKE_COMMITS)
    engine = CommitAnalyticsEngine(source=source, analyzers_factory=lambda: [FakeAnalyzer()])

    stop_date = date(2025, 6, 24)
    result = engine.run(stop_date=stop_date)["fake_analyzer"]

    assert len(result.list_sha) == 34


@freezegun.freeze_time("2025-07-02 00:05:00.000000")
def test_number_of_calls_with_start_and_stop_date():
    source = FakeCommitSource(FAKE_COMMITS)
    engine = CommitAnalyticsEngine(source=source, analyzers_factory=lambda: [FakeAnalyzer()])

    start_date = date(2025, 1, 1)
    stop_date = date(2025, 5, 1)
    result = engine.run(start_date=start_date, stop_date=stop_date)["fake_analyzer"]

    assert len(result.list_sha) == 9


@freezegun.freeze_time("2025-07-02 00:05:00.000000")
def test_number_of_calls_with_start_and_stop_date_are_mixed_up():
    source = FakeCommitSource(FAKE_COMMITS)
    engine = CommitAnalyticsEngine(source=source, analyzers_factory=lambda: [FakeAnalyzer()])

    start_date = date(2025, 5, 1)  # mistake
    stop_date = date(2025, 1, 1)  # mistake
    result = engine.run(start_date=start_date, stop_date=stop_date)["fake_analyzer"]

    assert len(result.list_sha) == 9


def test_file_engine_skips_symlinks_and_non_regular_files(tmp_path: Path):
    (tmp_path / "real.py").write_text("one\ntwo\n", encoding="utf-8")
    (tmp_path / "link.py").symlink_to(tmp_path / "real.py")
    (tmp_path / "dev.py").symlink_to("/dev/zero")
    os.mkfifo(tmp_path / "pipe.py")

    assert FileAnalyticsEngine(str(tmp_path)).run() == {".py": (1, 2)}
