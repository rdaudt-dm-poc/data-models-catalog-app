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


# --- the entries

def _actor(login: str | None) -> str:
    return login or "ghost"


def _entry(pr: dict, when: datetime, actor: str | None, kind: str, text: str, url: str | None = None) -> dict:
    return {"time": when.isoformat(), "pr": pr["number"], "title": pr["title"], "actor": _actor(actor),
            "kind": kind, "text": text, "url": url or pr["url"]}


def _pushes(pr: dict, since: datetime, until: datetime) -> list[dict]:
    """Commits by one author with gaps of at most PUSH_GAP are one push (commit time, not push time)."""
    commits = sorted(((parse_time(c["time"]), c["author"]) for c in pr["commits"]), key=lambda c: c[0])
    groups: list[list[tuple[datetime, str | None]]] = []
    for when, author in commits:
        if not since <= when < until:
            continue
        if groups and groups[-1][-1][1] == author and when - groups[-1][-1][0] <= PUSH_GAP:
            groups[-1].append((when, author))
        else:
            groups.append([(when, author)])
    return [_entry(pr, g[0][0], g[0][1], "pushed", f"pushed {len(g)} commit{'s' if len(g) != 1 else ''}")
            for g in groups]


def _check_entries(pr: dict) -> list[tuple[datetime, dict]]:
    found = []
    for c in pr["checks"]:
        when = parse_time(c["time"])
        if c["name"] == "ai-review":
            if (c["app_id"] == AI_REVIEW_APP_ID and c["conclusion"] in ("success", "failure")
                    and c["title"] not in QUIET_AI_TITLES):
                verdict = "passed" if c["conclusion"] == "success" else "found the change not compliant"
                found.append((when, _entry(pr, when, "ai-review", "ai_review", f"AI review {verdict}: {c['title']}")))
        elif c["conclusion"] == "failure":
            found.append((when, _entry(pr, when, c["name"], "check_failed", f"{c['name']} failed: {c['title']}")))
    return found


def _pr_entries(pr: dict, since: datetime, until: datetime) -> list[dict]:
    dated: list[tuple[datetime, dict]] = []
    dated.append((parse_time(pr["created_at"]),
                  _entry(pr, parse_time(pr["created_at"]), pr["author"], "opened", "opened the request")))
    for c in pr["comments"]:
        if c["is_bot"]:
            continue
        kind, text = ("decision", "recorded a decision") if c["is_decision"] else ("commented", "commented")
        when = parse_time(c["time"])
        dated.append((when, _entry(pr, when, c["author"], kind, text, c["url"])))
    for r in pr["reviews"]:
        when = parse_time(r["time"])
        dated.append((when, _entry(pr, when, r["author"], "reviewed",
                                   f"reviewed: {r['state'].replace('_', ' ').lower()}", r["url"])))
    dated += _check_entries(pr)
    if pr["state"] == "closed" and pr["closed_at"]:
        when = parse_time(pr["closed_at"])
        kind, text = ("merged", "merged") if pr["merged"] else ("closed_unmerged", "withdrew the request")
        dated.append((when, _entry(pr, when, pr["author"], kind, text)))
    inside = [(when, e) for when, e in dated if since <= when < until]
    inside += [(parse_time(e["time"]), e) for e in _pushes(pr, since, until)]
    return [e for _, e in sorted(inside, key=lambda pair: pair[0])]


def build_entries(prs: list[dict], since: datetime, until: datetime) -> list[dict]:
    """The window's events, flat: PRs by their latest event (newest last), oldest first within a PR."""
    per_pr = [found for found in (_pr_entries(p, since, until) for p in prs) if found]
    per_pr.sort(key=lambda found: parse_time(found[-1]["time"]))
    return [e for found in per_pr for e in found]


# --- waiting on the DA

def waiting_on_da(prs: list[dict], da_logins: set[str]) -> list[dict]:
    """Open pull requests whose latest team activity is newer than the DA's latest comment or review."""
    da = {login.lower() for login in da_logins}

    def is_da(login: str | None) -> bool:
        return bool(login) and login.lower() in da

    waiting = []
    for pr in prs:
        if pr["state"] != "open" or is_da(pr["author"]):
            continue
        team = [parse_time(pr["created_at"])]
        team += [parse_time(c["time"]) for c in pr["commits"] if not is_da(c["author"])]
        team += [parse_time(c["time"]) for c in pr["comments"] if not c["is_bot"] and not is_da(c["author"])]
        team += [parse_time(r["time"]) for r in pr["reviews"] if not is_da(r["author"])]
        mine = [parse_time(c["time"]) for c in pr["comments"] if not c["is_bot"] and is_da(c["author"])]
        mine += [parse_time(r["time"]) for r in pr["reviews"] if is_da(r["author"])]
        latest = max(team)
        if not mine or latest > max(mine):
            waiting.append({"pr": pr["number"], "title": pr["title"], "url": pr["url"],
                            "since": latest.isoformat()})
    return sorted(waiting, key=lambda w: w["since"])
