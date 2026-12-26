"""The state of a modeling session, as JSON. Read-only: it changes nothing.

Run in the models repository (or set DMC_MODELS_ROOT):

    python -m tools.session_status

Every git and gh command goes through one `run` callable so tests can stub it.
Problems are reported in `errors`, never raised; the exit code is always 0.
"""

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlsplit

import yaml

from tools import project_config
from tools.paths import APP_ROOT, models_root, parse_pin

Run = Callable[[list], subprocess.CompletedProcess]

_REFS = ["git", "for-each-ref", "--format=%(refname:short)|%(objectname)|%(upstream)|%(upstream:track)",
         "refs/heads"]


PR_FIELDS = ("number,title,state,headRefName,headRefOid,isDraft,mergedAt,closedAt,"
             "reviewDecision,mergeStateStatus,statusCheckRollup,url")
RECENT_DAYS = 14
PEOPLE = APP_ROOT / "config" / "people.yaml"


class GitHubUnreachable(Exception):
    pass


def _run(cmd: list) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, cwd=models_root(), capture_output=True, encoding="utf-8")
    except FileNotFoundError:
        return subprocess.CompletedProcess(cmd, 127, "", f"{cmd[0]}: not found")


def _out(run: Run, cmd: list) -> str | None:
    done = run(cmd)
    return done.stdout.strip() if done.returncode == 0 else None


def local_branches(run: Run) -> list[dict]:
    """Each local branch: name, sha, upstream, track, ahead (of its upstream) and never_pushed."""
    done = run(_REFS)
    branches = []
    for line in (done.stdout.splitlines() if done.returncode == 0 else []):
        name, sha, upstream, track = (line.split("|") + ["", "", "", ""])[:4]
        never_pushed = False
        if not upstream:
            count = _out(run, ["git", "rev-list", "--count", name, "--not", "--remotes"])
            never_pushed = bool(count and int(count) > 0)
        branches.append({"name": name, "sha": sha, "upstream": upstream, "track": track,
                         "ahead": "ahead" in track, "never_pushed": never_pushed})
    return branches


def fetch_my_prs(run: Run) -> list[dict]:
    """The user's pull requests, any state, newest first. Raises GitHubUnreachable."""
    done = run(["gh", "pr", "list", "--author", "@me", "--state", "all", "--limit", "100",
                "--json", PR_FIELDS])
    if done.returncode:
        raise GitHubUnreachable(done.stderr.strip() or "gh pr list failed")
    return json.loads(done.stdout or "[]")


def ci_state(rollup: list[dict]) -> str:
    """none (no checks), failing, pending or passing."""
    if not rollup:
        return "none"
    failed = pending = False
    for item in rollup:
        if item.get("__typename") == "StatusContext":
            failed |= item.get("state") in ("FAILURE", "ERROR")
            pending |= item.get("state") == "PENDING"
        else:
            failed |= item.get("conclusion") in ("FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED")
            pending |= item.get("status") != "COMPLETED"
    return "failing" if failed else "pending" if pending else "passing"


_REVIEW = {"APPROVED": "approved", "CHANGES_REQUESTED": "changes_requested"}


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def open_prs(prs: list[dict]) -> list[dict]:
    return [{"number": p["number"], "title": p["title"], "url": p["url"], "branch": p["headRefName"],
             "draft": p["isDraft"], "ci": ci_state(p["statusCheckRollup"]),
             "review": _REVIEW.get(p["reviewDecision"], "pending"),
             "behind": p["mergeStateStatus"] == "BEHIND", "conflicts": p["mergeStateStatus"] == "DIRTY"}
            for p in prs if p["state"] == "OPEN"]


def recent_prs(prs: list[dict], now: datetime) -> list[dict]:
    found = []
    for p in prs:
        when = p["mergedAt"] if p["state"] == "MERGED" else p["closedAt"] if p["state"] == "CLOSED" else None
        if when and now - _when(when) <= timedelta(days=RECENT_DAYS):
            found.append({"number": p["number"], "title": p["title"], "url": p["url"],
                          "outcome": p["state"].lower(), "when": when})
    return found


def branches_in_main(run: Run, branches: list[dict]) -> set[str]:
    """Names of branches whose tip is an ancestor of origin/main but not its tip.

    Catches merged work that has no PR record or upstream to say so (never pushed, or pushed
    under another name). A branch sitting exactly at the tip is skipped: it cannot be told
    apart from one just created from main.
    """
    tip = _out(run, ["git", "rev-parse", "origin/main"])
    if not tip:
        return set()
    return {b["name"] for b in branches if b["sha"] != tip
            and run(["git", "merge-base", "--is-ancestor", b["sha"], "origin/main"]).returncode == 0}


def merged_branches(branches: list[dict], prs: list[dict], current: str,
                    in_main: set[str] = frozenset()) -> list[dict]:
    """Local branches that are safe to offer for deletion, with why.

    pr_merged: a merged PR has this branch name and the local tip is that PR's head, so nothing
    was added after the merge. upstream_gone: the remote branch is deleted and no PR says more.
    in_main: every commit is already in origin/main (see branches_in_main).
    Never the current branch, main, a branch with an open PR, or one ahead of its upstream.
    """
    found = []
    for b in branches:
        name = b["name"]
        if name in (current, "main") or b["ahead"] or b["never_pushed"]:
            continue
        mine = [p for p in prs if p["headRefName"] == name]
        if any(p["state"] == "OPEN" for p in mine):
            continue
        merged = [p for p in mine if p["state"] == "MERGED"]
        match = next((p for p in merged if p["headRefOid"] == b["sha"]), None)
        if match:
            found.append({"branch": name, "reason": "pr_merged", "pr_number": match["number"]})
        elif name in in_main:
            found.append({"branch": name, "reason": "in_main", "pr_number": None})
        elif "gone" in b["track"] and not merged:
            found.append({"branch": name, "reason": "upstream_gone", "pr_number": None})
    return found


def is_da(login: str | None, people_path=None) -> bool:
    """True when the deployment lists the login as `da`. Unknown or missing logins are not."""
    if people_path is None and (models_root() / project_config.PROJECT_FILE).is_file():
        return project_config.is_da(login)
    people = yaml.safe_load((people_path or PEOPLE).read_text(encoding="utf-8")) or {}
    return bool(login) and {k.lower(): v for k, v in people.items()}.get(login.lower()) == "da"


def fetch_review_requests(run: Run) -> list[dict]:
    done = run(["gh", "pr", "list", "--search", "review-requested:@me", "--state", "open",
                "--json", "number,title,url,author"])
    if done.returncode:
        raise GitHubUnreachable(done.stderr.strip() or "gh pr list failed")
    return [{"number": p["number"], "title": p["title"], "url": p["url"],
             "author": (p.get("author") or {}).get("login")} for p in json.loads(done.stdout or "[]")]


def _identity(run: Run, errors: list) -> dict:
    login = _out(run, ["gh", "api", "user", "--jq", ".login"]) or None
    remote = _out(run, ["git", "remote", "get-url", "origin"]) or ""
    remote_user = urlsplit(remote).username if remote.startswith("http") else None
    expected = os.environ.get("DMC_EXPECTED_LOGIN") or None
    matches = None if expected is None else (login == expected and remote_user == expected)
    if login is None:
        errors.append({"code": "not_signed_in", "message": "The GitHub CLI is not signed in."})
    elif matches is False:
        errors.append({"code": "identity_mismatch",
                       "message": f"Signed in as {login}, remote user {remote_user}, expected {expected}."})
    return {"login": login, "remote_user": remote_user, "expected": expected, "matches": matches}


def _app_pin() -> dict | None:
    pin_file = models_root() / "app.pin"
    if not pin_file.is_file():
        return None
    return parse_pin(pin_file.read_text(encoding="utf-8"), str(pin_file))


def gather(run: Run = _run, now: datetime | None = None) -> dict:
    errors: list = []
    identity = _identity(run, errors)
    branches = local_branches(run)
    tree = {"branch": _out(run, ["git", "branch", "--show-current"]) or "",
            "dirty": bool(_out(run, ["git", "status", "--porcelain"])),
            "unpushed": [b["name"] for b in branches if b["ahead"] or b["never_pushed"]]}
    now = now or datetime.now(timezone.utc)
    opened, recent, merged, requests = [], [], [], []
    if not errors:
        try:
            prs = fetch_my_prs(run)
            opened, recent = open_prs(prs), recent_prs(prs, now)
            merged = merged_branches(branches, prs, tree["branch"], branches_in_main(run, branches))
            if is_da(identity["login"]):
                requests = fetch_review_requests(run)
        except GitHubUnreachable as problem:
            errors.append({"code": "github_unreachable", "message": str(problem)})
    return {"identity": identity, "tree": tree, "app_pin": _app_pin(), "merged_branches": merged,
            "open_prs": opened, "recent_prs": recent, "review_requests": requests, "errors": errors}


def main() -> int:
    print(json.dumps(gather(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
