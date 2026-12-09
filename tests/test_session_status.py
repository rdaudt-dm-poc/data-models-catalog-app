import json
import subprocess

import pytest

from tools import session_status as ss

SHA = "a" * 40
LOGIN = ("gh", "api", "user", "--jq", ".login")
REMOTE = ("git", "remote", "get-url", "origin")
BRANCH = ("git", "branch", "--show-current")
STATUS = ("git", "status", "--porcelain")
REFS = ("git", "for-each-ref", "--format=%(refname:short)|%(objectname)|%(upstream)|%(upstream:track)",
        "refs/heads")


def fake_run(table):
    """A runner that answers the listed commands and fails every other one. `.calls` records them."""
    calls = []

    def run(cmd):
        calls.append(tuple(cmd))
        code, out = table.get(tuple(cmd), (1, ""))
        return subprocess.CompletedProcess(cmd, code, out, "")

    run.calls = calls
    return run


def table(login="roquedaudt", remote="https://roquedaudt@github.com/o/r.git", branch="main",
          status="", refs="main|%s|origin/main|\n" % SHA, extra=None):
    base = {LOGIN: (0, login + "\n"), REMOTE: (0, remote + "\n"), BRANCH: (0, branch + "\n"),
            STATUS: (0, status), REFS: (0, refs)}
    base.update(extra or {})
    return base


@pytest.fixture(autouse=True)
def models(tmp_path, monkeypatch):
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    monkeypatch.delenv("DMC_EXPECTED_LOGIN", raising=False)
    return tmp_path


def test_identity_matches_when_login_and_remote_user_equal_the_expected_login(monkeypatch):
    monkeypatch.setenv("DMC_EXPECTED_LOGIN", "roquedaudt")
    result = ss.gather(fake_run(table()))
    assert result["identity"] == {"login": "roquedaudt", "remote_user": "roquedaudt",
                                  "expected": "roquedaudt", "matches": True}
    assert result["errors"] == []


def test_identity_mismatch_is_an_error_and_skips_remote_reads(monkeypatch):
    monkeypatch.setenv("DMC_EXPECTED_LOGIN", "roquedaudt")
    run = fake_run(table(login="rdaudt"))
    result = ss.gather(run)
    assert result["identity"]["matches"] is False
    assert [e["code"] for e in result["errors"]] == ["identity_mismatch"]
    assert not [c for c in run.calls if c[:2] == ("gh", "pr")]


def test_signed_out_gh_is_a_not_signed_in_error():
    t = table()
    t[LOGIN] = (1, "")
    result = ss.gather(fake_run(t))
    assert result["identity"]["login"] is None
    assert [e["code"] for e in result["errors"]] == ["not_signed_in"]


def test_expected_login_unset_gives_matches_none_and_no_error():
    result = ss.gather(fake_run(table()))
    assert result["identity"]["matches"] is None
    assert result["errors"] == []


def test_tree_reports_branch_dirty_and_unpushed():
    refs = (f"model/x|{SHA}|origin/model/x|[ahead 2]\n"
            f"model/y|{SHA}||\n"
            f"main|{SHA}|origin/main|\n")
    t = table(branch="model/x", status=" M a.yaml\n", refs=refs,
              extra={("git", "rev-list", "--count", "model/y", "--not", "--remotes"): (0, "3\n")})
    tree = ss.gather(fake_run(t))["tree"]
    assert tree == {"branch": "model/x", "dirty": True, "unpushed": ["model/x", "model/y"]}


def test_a_never_pushed_branch_with_no_new_commits_is_not_unpushed():
    refs = f"model/z|{SHA}||\n"
    t = table(refs=refs, extra={("git", "rev-list", "--count", "model/z", "--not", "--remotes"): (0, "0\n")})
    assert ss.gather(fake_run(t))["tree"]["unpushed"] == []


def test_detached_head_gives_an_empty_branch():
    result = ss.gather(fake_run(table(branch="")))
    assert result["tree"]["branch"] == ""


def test_missing_app_pin_is_null_and_present_pin_is_parsed(models):
    assert ss.gather(fake_run(table()))["app_pin"] is None
    (models / "app.pin").write_text(f"repo: o/app\nsha: {SHA}\n", encoding="utf-8")
    assert ss.gather(fake_run(table()))["app_pin"]["sha"] == SHA


def test_main_prints_json_and_returns_zero(monkeypatch, capsys):
    monkeypatch.setattr(ss, "gather", lambda: {"errors": []})
    assert ss.main() == 0
    assert json.loads(capsys.readouterr().out) == {"errors": []}
