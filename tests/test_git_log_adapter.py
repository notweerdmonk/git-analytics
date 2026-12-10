"""GitLogSource parsing, including the per-file numstat `files` field."""

from git_analytics.entities import FileChangeStats
from git_analytics.sources.git_log_adapter import GitLogSource

LOG_TEXT = """commit abc1234deadbeef
Author: Ann Example <ann@example.com>
Date: 2025-01-01T10:00:00+00:00

    feat: add the thing

3\t1\tpkg/a.py
-\t-\tassets/logo.png
2\t0\tpkg/b.py

commit def5678cafebabe
Author: Bob Example <bob@example.com>
Date: 2025-01-02T11:00:00+00:00

    fix: tweak

1\t4\tpkg/a.py
"""


def test_yield_commits_populates_files_and_totals():
    commits = list(GitLogSource(LOG_TEXT).iter_commits())

    assert len(commits) == 2

    first = commits[0]
    assert first.sha == "abc1234deadbeef"
    assert first.commit_author == "Ann Example"
    assert first.message == "feat: add the thing"
    assert first.lines_insertions == 5
    assert first.lines_deletions == 1
    assert first.files_changed == 3
    assert first.files == {
        "pkg/a.py": FileChangeStats(insertions=3, deletions=1),
        "assets/logo.png": FileChangeStats(insertions=0, deletions=0),
        "pkg/b.py": FileChangeStats(insertions=2, deletions=0),
    }

    second = commits[1]
    assert second.commit_author == "Bob Example"
    assert second.files == {"pkg/a.py": FileChangeStats(insertions=1, deletions=4)}


def test_repeated_path_in_one_commit_accumulates():
    text = LOG_TEXT.replace("2\t0\tpkg/b.py", "1\t2\tpkg/a.py")
    commits = list(GitLogSource(text).iter_commits())

    assert commits[0].files["pkg/a.py"] == FileChangeStats(insertions=4, deletions=3)
    assert commits[0].files_changed == 3


def test_empty_input_yields_no_commits():
    assert list(GitLogSource("").iter_commits()) == []
