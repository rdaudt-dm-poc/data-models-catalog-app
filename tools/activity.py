"""The activity log for the data architect: what happened on the pull requests in a window.

Only reads GitHub. The window arrives as exact times (the skill turns the architect's
words into them); the only state kept is the "last look", a timestamp in the models
repository's .git directory, written only by `--mark-seen`.
"""

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tools.paths import models_root

FIRST_RUN_SPAN = timedelta(hours=24)
PUSH_GAP = timedelta(minutes=10)
PR_LIMIT = 100
AI_REVIEW_APP_ID = 5986108  # the checks app that posts `ai-review`; same id as notify-review.yml
QUIET_AI_TITLES = {"No verdict", "The AI review did not run", "No model changes"}


def parse_time(text: str) -> datetime:
    """An ISO-8601 time with an offset, as UTC. Naive times are refused: the caller owns the time zone."""
    when = datetime.fromisoformat(text.strip())
    if when.tzinfo is None:
        raise ValueError(f"time has no offset: {text!r}")
    return when.astimezone(timezone.utc)


def last_look_path() -> Path:
    root = models_root()
    done = subprocess.run(["git", "rev-parse", "--git-path", "dmc-last-look"], cwd=root,
                          capture_output=True, text=True, check=True)
    return (root / done.stdout.strip()).resolve()


def read_last_look(path: Path) -> datetime | None:
    try:
        return parse_time(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_last_look(path: Path, when: datetime) -> None:
    path.write_text(when.astimezone(timezone.utc).isoformat(), encoding="utf-8")


def resolve_window(since: str | None, until: str | None, use_last_look: bool,
                   last_look: datetime | None, now: datetime) -> dict:
    end = parse_time(until) if until else now
    first_run = False
    if use_last_look:
        first_run = last_look is None
        start = now - FIRST_RUN_SPAN if first_run else last_look
        source = "last-look"
    else:
        start = parse_time(since)
        source = "explicit"
    return {"since": start.isoformat(), "until": end.isoformat(), "source": source, "first_run": first_run}
