"""Tracked files name no particular person or organization, except where a file says it is an example."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = ("rdaudt", "roquedaudt")
ALLOWED_PATHS = (
    "tests/test_no_personal_identifiers.py",
    "docs/demo-setup.md",  # worked examples: the demo's real accounts
    "docs/demo-script.md",
    "docs/e2e-walkthrough.md",
    "docs/pr151-guided-tour.html",  # a walkthrough of one real demo pull request, with its links
    "docs/foundations-results.md",  # a record of what was verified for the demo
    "docs/superpowers/",  # design history
)


def _tracked():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [p for p in out.splitlines() if p]


def test_no_personal_identifiers_in_tracked_files():
    found = []
    for rel in _tracked():
        if rel.startswith(ALLOWED_PATHS) or rel in ALLOWED_PATHS:
            continue
        try:
            text = (ROOT / rel).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if any(word in line.lower() for word in FORBIDDEN):
                found.append(f"{rel}:{n}")
    assert not found, "personal identifiers in: " + ", ".join(found)
