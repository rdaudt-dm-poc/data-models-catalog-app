import json
import subprocess
from datetime import datetime, timezone

import pytest

from tools import session_status as ss

SHA = "a" * 40
LOGIN = ("gh", "api", "user", "--jq", ".login")
REMOTE = ("git", "remote", "get-url", "origin")
BRANCH = ("git", "branch", "--show-current")
STATUS = ("git", "status", "--porcelain")
PRS = ("gh", "pr", "list", "--author", "@me", "--state", "all", "--limit", "100", "--json", ss.PR_FIELDS)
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
            STATUS: (0, status), REFS: (0, refs), PRS: (0, "[]")}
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


# --- pull requests

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def pr(number=1, state="OPEN", branch="model/x", sha=SHA, review="", merge_state="CLEAN", rollup=None,
       merged_at=None, closed_at=None, draft=False):
    return {"number": number, "title": f"PR {number}", "url": f"https://github.com/o/r/pull/{number}",
            "state": state, "headRefName": branch, "headRefOid": sha, "isDraft": draft,
            "mergedAt": merged_at, "closedAt": closed_at, "reviewDecision": review,
            "mergeStateStatus": merge_state, "statusCheckRollup": rollup or []}


def with_prs(prs, **kw):
    return table(extra={PRS: (0, json.dumps(prs))}, **kw)


def check(conclusion="SUCCESS", status="COMPLETED"):
    return {"__typename": "CheckRun", "status": status, "conclusion": conclusion}


def context(state):
    return {"__typename": "StatusContext", "state": state}


def test_ci_state_none_for_no_checks():
    assert ss.ci_state([]) == "none"


@pytest.mark.parametrize("rollup,expected", [
    ([check(), context("SUCCESS")], "passing"),
    ([check(), check("FAILURE")], "failing"),
    ([check(), context("ERROR")], "failing"),
    ([check(), check(None, "IN_PROGRESS")], "pending"),
    ([check(), context("PENDING")], "pending"),
    ([check("FAILURE"), check(None, "QUEUED")], "failing"),
])
def test_ci_state_failing_pending_passing(rollup, expected):
    assert ss.ci_state(rollup) == expected


def test_open_prs_map_review_behind_and_conflicts():
    prs = [pr(1, review="APPROVED", rollup=[check()]),
           pr(2, review="CHANGES_REQUESTED", merge_state="BEHIND", draft=True),
           pr(3, review="REVIEW_REQUIRED", merge_state="DIRTY", rollup=[check("FAILURE")])]
    got = ss.gather(fake_run(with_prs(prs)), now=NOW)["open_prs"]
    assert [(p["number"], p["review"], p["ci"], p["behind"], p["conflicts"], p["draft"]) for p in got] == [
        (1, "approved", "passing", False, False, False),
        (2, "changes_requested", "none", True, False, True),
        (3, "pending", "failing", False, True, False)]
    assert got[0]["branch"] == "model/x" and got[0]["url"].endswith("/pull/1")


def test_recent_prs_only_inside_fourteen_days_with_injected_now():
    prs = [pr(1, "MERGED", merged_at="2026-12-03T10:00:00Z"),
           pr(2, "CLOSED", closed_at="2026-12-07T10:00:00Z"),
           pr(3, "MERGED", merged_at="2026-11-20T10:00:00Z"),
           pr(4, "OPEN")]
    got = ss.gather(fake_run(with_prs(prs)), now=NOW)["recent_prs"]
    assert [(p["number"], p["outcome"]) for p in got] == [(1, "merged"), (2, "closed")]
    assert got[0]["when"] == "2026-12-03T10:00:00Z"


def test_unreachable_github_is_an_error_not_a_crash():
    t = table()
    del t[PRS]
    result = ss.gather(fake_run(t), now=NOW)
    assert [e["code"] for e in result["errors"]] == ["github_unreachable"]
    assert result["open_prs"] == [] and result["recent_prs"] == []


# --- merged branches

OTHER = "b" * 40


def branch(name, sha=SHA, upstream="origin/x", track="", ahead=False, never_pushed=False):
    return {"name": name, "sha": sha, "upstream": upstream, "track": track,
            "ahead": ahead, "never_pushed": never_pushed}


def test_squash_merged_branch_is_a_candidate_by_pr_state():
    prs = [pr(7, "MERGED", branch="model/a", sha=SHA, merged_at="2026-12-01T00:00:00Z")]
    got = ss.merged_branches([branch("model/a"), branch("main")], prs, current="main")
    assert got == [{"branch": "model/a", "reason": "pr_merged", "pr_number": 7}]


def test_gone_upstream_without_a_pr_is_a_candidate_with_that_reason():
    got = ss.merged_branches([branch("model/b", track="[gone]")], [], current="main")
    assert got == [{"branch": "model/b", "reason": "upstream_gone", "pr_number": None}]


def test_branch_with_commits_added_after_the_merge_is_not_a_candidate():
    prs = [pr(7, "MERGED", branch="model/a", sha=OTHER)]
    assert ss.merged_branches([branch("model/a", track="[gone]")], prs, current="main") == []


def test_open_pr_branch_current_branch_and_main_are_never_candidates():
    prs = [pr(1, "OPEN", branch="model/open"),
           pr(2, "MERGED", branch="model/here", sha=SHA), pr(3, "MERGED", branch="main", sha=SHA)]
    branches = [branch("model/open", track="[gone]"), branch("model/here"), branch("main")]
    assert ss.merged_branches(branches, prs, current="model/here") == []


def test_branch_ahead_of_its_upstream_is_not_a_candidate():
    prs = [pr(7, "MERGED", branch="model/a", sha=SHA)]
    assert ss.merged_branches([branch("model/a", track="[ahead 1]", ahead=True)], prs, current="main") == []


def test_gather_lists_the_candidates():
    refs = f"main|{SHA}|origin/main|\nmodel/a|{SHA}|origin/model/a|[gone]\n"
    prs = [pr(7, "MERGED", branch="model/a", sha=SHA, merged_at="2026-12-01T00:00:00Z")]
    got = ss.gather(fake_run(with_prs(prs, refs=refs)), now=NOW)["merged_branches"]
    assert got == [{"branch": "model/a", "reason": "pr_merged", "pr_number": 7}]


# --- review requests

SEARCH = ("gh", "pr", "list", "--search", "review-requested:@me", "--state", "open",
          "--json", "number,title,url,author")


def people(tmp_path, text):
    path = tmp_path / "people.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_is_da_reads_the_role_from_people_yaml(tmp_path):
    path = people(tmp_path, "rdaudt: da\nroquedaudt: project\n")
    assert ss.is_da("rdaudt", path) is True
    assert ss.is_da("roquedaudt", path) is False


def test_login_missing_from_people_yaml_is_not_a_da(tmp_path):
    assert ss.is_da("stranger", people(tmp_path, "rdaudt: da\n")) is False
    assert ss.is_da(None, people(tmp_path, "rdaudt: da\n")) is False


def test_da_gets_review_requests(tmp_path, monkeypatch):
    monkeypatch.setattr(ss, "PEOPLE", people(tmp_path, "roquedaudt: da\n"))
    found = [{"number": 9, "title": "Rename X", "url": "https://github.com/o/r/pull/9",
              "author": {"login": "someone"}}]
    t = table(extra={SEARCH: (0, json.dumps(found))})
    got = ss.gather(fake_run(t), now=NOW)["review_requests"]
    assert got == [{"number": 9, "title": "Rename X", "url": "https://github.com/o/r/pull/9",
                    "author": "someone"}]


def test_project_member_gets_none_and_no_gh_search_call(tmp_path, monkeypatch):
    monkeypatch.setattr(ss, "PEOPLE", people(tmp_path, "roquedaudt: project\n"))
    run = fake_run(table())
    assert ss.gather(run, now=NOW)["review_requests"] == []
    assert SEARCH not in run.calls


# --- merged but never pushed

MAIN_SHA = "c" * 40


def test_a_branch_whose_commits_are_all_in_main_is_a_candidate():
    got = ss.merged_branches([branch("docs/x", upstream="")], [], current="main", in_main={"docs/x"})
    assert got == [{"branch": "docs/x", "reason": "in_main", "pr_number": None}]


def test_in_main_never_offers_the_current_branch_or_one_with_an_open_pr():
    prs = [pr(1, "OPEN", branch="docs/open")]
    got = ss.merged_branches([branch("docs/open", upstream=""), branch("docs/here", upstream="")], prs,
                             current="docs/here", in_main={"docs/open", "docs/here"})
    assert got == []


def test_branches_in_main_excludes_a_branch_sitting_at_the_main_tip():
    merge_base = lambda sha: ("git", "merge-base", "--is-ancestor", sha, "origin/main")
    t = table(extra={("git", "rev-parse", "origin/main"): (0, MAIN_SHA + "\n"),
                     merge_base(SHA): (0, ""), merge_base(MAIN_SHA): (0, ""), merge_base(OTHER): (1, "")})
    branches = [branch("old", sha=SHA), branch("fresh", sha=MAIN_SHA), branch("live", sha=OTHER)]
    assert ss.branches_in_main(fake_run(t), branches) == {"old"}


def test_branches_in_main_is_empty_when_origin_main_is_unknown():
    assert ss.branches_in_main(fake_run(table()), [branch("old")]) == set()


def test_gather_lists_a_merged_never_pushed_branch():
    refs = f"main|{MAIN_SHA}|origin/main|\ndocs/x|{SHA}||\n"
    t = with_prs([], refs=refs)
    t.update({("git", "rev-list", "--count", "docs/x", "--not", "--remotes"): (0, "0\n"),
              ("git", "rev-parse", "origin/main"): (0, MAIN_SHA + "\n"),
              ("git", "merge-base", "--is-ancestor", SHA, "origin/main"): (0, "")})
    got = ss.gather(fake_run(t), now=NOW)["merged_branches"]
    assert got == [{"branch": "docs/x", "reason": "in_main", "pr_number": None}]
