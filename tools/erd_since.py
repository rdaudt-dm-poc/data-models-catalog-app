"""Find the commit a co-design session compares against: my newest commit since the fork. Read-only git."""
from __future__ import annotations

import subprocess
from pathlib import Path


def _git(root: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True,
                              encoding="utf-8", errors="replace")
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def find_since(root: Path, base_ref: str | None = None, explicit: str | None = None) -> tuple[str | None, str]:
    """(commit sha or None, note). The note is "" when a sha is returned or nothing needs saying.

    explicit names the commit directly; an explicit ref that is not a commit raises ValueError.
    Otherwise: the newest commit authored by git config user.email between the fork point and HEAD.
    """
    root = Path(root)
    if explicit:
        sha = _git(root, "rev-parse", "--verify", "--quiet", f"{explicit}^{{commit}}")
        if sha is None:
            raise ValueError(f"unknown ref: {explicit}")
        return sha, ""
    fork = None
    for ref in ([base_ref] if base_ref else ["origin/main", "main"]):
        fork = _git(root, "merge-base", ref, "HEAD")
        if fork:
            break
    if not fork:
        return None, ""
    if _git(root, "rev-list", f"{fork}..HEAD") is None:
        return None, ""
    email = _git(root, "config", "user.email")
    if not email:
        return None, "git user.email is not set, so your own commits cannot be found."
    found = _git(root, "log", "--format=%H", f"--author=<{email}>", "--fixed-strings",
                 "--regexp-ignore-case", "--topo-order", f"{fork}..HEAD")
    if not found:
        return None, "no commit of yours on this branch yet."
    return found.splitlines()[0], ""
