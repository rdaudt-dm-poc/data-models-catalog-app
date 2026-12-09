"""The state of a modeling session, as JSON. Read-only: it changes nothing.

Run in the models repository (or set DMC_MODELS_ROOT):

    python -m tools.session_status

Every git and gh command goes through one `run` callable so tests can stub it.
Problems are reported in `errors`, never raised; the exit code is always 0.
"""

import json
import os
import subprocess
from datetime import datetime
from typing import Callable
from urllib.parse import urlsplit

from tools.paths import models_root, parse_pin

Run = Callable[[list], subprocess.CompletedProcess]

_REFS = ["git", "for-each-ref", "--format=%(refname:short)|%(objectname)|%(upstream)|%(upstream:track)",
         "refs/heads"]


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
    return {"identity": identity, "tree": tree, "app_pin": _app_pin(), "merged_branches": [],
            "open_prs": [], "recent_prs": [], "review_requests": [], "errors": errors}


def main() -> int:
    print(json.dumps(gather(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
