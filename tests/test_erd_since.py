import shutil
from pathlib import Path

import pytest

from tests.gitutil import git
from tools.erd_since import find_since

FIXTURES = Path(__file__).parent / "fixtures" / "models"


@pytest.fixture
def repo(tmp_path):
    shutil.copytree(FIXTURES, tmp_path / "models")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


@pytest.fixture
def no_global_config(tmp_path_factory, monkeypatch):
    empty = tmp_path_factory.mktemp("gitcfg") / "empty"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def commit_by(root, email, name):
    (root / f"{name}.txt").write_text(name)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", name, "--author", f"{name} <{email}>")
    return git(root, "rev-parse", "HEAD")


def test_since_is_the_newest_commit_by_me_after_the_fork(repo, no_global_config):
    git(repo, "config", "user.email", "me@example.com")
    git(repo, "switch", "-q", "-c", "model/x")
    a = commit_by(repo, "me@example.com", "a")
    commit_by(repo, "other@example.com", "b")
    assert find_since(repo) == (a, "")


def test_since_is_none_with_a_note_when_i_authored_nothing(repo, no_global_config):
    git(repo, "config", "user.email", "me@example.com")
    git(repo, "switch", "-q", "-c", "model/x")
    commit_by(repo, "other@example.com", "b")
    sha, note = find_since(repo)
    assert sha is None and "no commit of yours" in note


def test_since_is_none_with_a_note_without_user_email(repo, no_global_config):
    git(repo, "switch", "-q", "-c", "model/x")
    commit_by(repo, "other@example.com", "b")
    sha, note = find_since(repo)
    assert sha is None and "user.email" in note


def test_since_on_main_itself_is_none(repo, no_global_config):
    assert find_since(repo) == (None, "")


def test_explicit_ref_wins_and_unknown_ref_raises(repo):
    git(repo, "switch", "-q", "-c", "model/x")
    commit_by(repo, "other@example.com", "b")
    expected = git(repo, "rev-parse", "HEAD~1")
    assert find_since(repo, explicit="HEAD~1") == (expected, "")
    with pytest.raises(ValueError, match="unknown ref: nope"):
        find_since(repo, explicit="nope")


def test_fork_point_comes_from_base_ref(repo, no_global_config):
    git(repo, "config", "user.email", "me@example.com")
    git(repo, "switch", "-q", "-c", "model/x")
    a = commit_by(repo, "me@example.com", "a")
    assert find_since(repo, base_ref="main") == (a, "")


def test_not_a_repo_is_none(tmp_path):
    assert find_since(tmp_path) == (None, "")


def test_since_matches_the_whole_address_and_returns_the_newest_own_commit(repo, no_global_config):
    git(repo, "config", "user.email", "me@example.com")
    git(repo, "switch", "-q", "-c", "model/x")
    commit_by(repo, "me@example.com", "a")
    b = commit_by(repo, "me@example.com", "b")
    commit_by(repo, "some@example.com", "c")
    assert find_since(repo) == (b, "")


def test_since_does_not_match_a_longer_address(repo, no_global_config):
    git(repo, "config", "user.email", "me@example.com")
    git(repo, "switch", "-q", "-c", "model/x")
    commit_by(repo, "me@example.com.au", "a")
    sha, note = find_since(repo)
    assert sha is None and "no commit of yours" in note
