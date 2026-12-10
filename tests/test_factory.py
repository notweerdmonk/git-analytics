from datetime import date

from git import Actor, Repo

from git_analytics.engine import CommitAnalyticsEngine
from git_analytics.factory import _repo_name, build_engine, make_analyzers, make_json_payload
from tests.fakes import FAKE_COMMITS, FakeAnalyzer, FakeCommitSource

AUTHOR = Actor("Test", "test@example.com")


def make_repo(path):
    repo = Repo.init(path)
    repo.index.commit("initial", author=AUTHOR, committer=AUTHOR)
    return repo


def test_build_engine_uses_the_repo_path(tmp_path):
    repo_path = tmp_path / "project"
    repo_path.mkdir()
    make_repo(repo_path)
    (repo_path / "module.py").write_text("print('hi')\n", encoding="utf-8")

    engine = build_engine(str(repo_path))

    result = engine.run()
    assert result["additional_data"]["name_branch"] == "master"
    assert result["additional_data"]["name_repo"] == "project"
    assert "extension_stats" not in result["additional_data"]


def test_build_engine_can_include_file_stats(tmp_path):
    repo_path = tmp_path / "project"
    repo_path.mkdir()
    make_repo(repo_path)
    (repo_path / "module.py").write_text("print('hi')\n", encoding="utf-8")

    engine = build_engine(str(repo_path), include_file_stats=True)

    extension_stats = engine.run()["additional_data"]["extension_stats"]
    assert extension_stats[".py"] == (1, 1)


def test_make_analyzers_returns_a_fresh_list():
    first = make_analyzers()
    second = make_analyzers()

    assert [a.name for a in first] == [
        "authors_statistics",
        "commits_summary",
        "commit_type",
        "historical_statistics",
        "language_statistics",
        "lines_statistics",
    ]
    assert first is not second
    assert all(a is not b for a, b in zip(first, second))


def test_make_json_payload_returns_plain_dicts():
    engine = CommitAnalyticsEngine(source=FakeCommitSource(FAKE_COMMITS), analyzers_factory=lambda: [FakeAnalyzer()])

    payload = make_json_payload(engine.run(start_date=date(2025, 1, 1), stop_date=date(2025, 5, 1)))

    assert isinstance(payload["fake_analyzer"], dict)
    assert len(payload["fake_analyzer"]["list_sha"]) == 9
    assert payload["post_data"]["bus_factor"] == 1


def test_build_engine_survives_detached_head(tmp_path):
    repo_path = tmp_path / "project"
    repo_path.mkdir()
    repo = make_repo(repo_path)
    repo.head.reset(repo.head.commit, index=True, working_tree=True)
    repo.git.checkout(repo.head.commit.hexsha)

    engine = build_engine(str(repo_path))

    name_branch = engine.run()["additional_data"]["name_branch"]
    assert name_branch.startswith("(detached ")


def test_repo_name_for_bare_and_dotgit_paths(tmp_path):
    bare = tmp_path / "bare.git"
    Repo.init(bare, bare=True)
    assert _repo_name(Repo(str(bare))) == "bare"

    bare_plain = tmp_path / "mirror"
    Repo.init(bare_plain, bare=True)
    assert _repo_name(Repo(str(bare_plain))) == "mirror"

    worktree = tmp_path / "proj"
    worktree.mkdir()
    repo = make_repo(worktree)
    assert _repo_name(repo) == "proj"
    assert _repo_name(Repo(str(worktree / ".git"))) == "proj"
