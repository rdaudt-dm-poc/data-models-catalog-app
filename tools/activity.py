"""The activity log for the data architect: what happened on the pull requests in a window.

Only reads GitHub. The window arrives as exact times (the skill turns the architect's
words into them); the only state kept is the "last look", a timestamp in the models
repository's .git directory, written only by `--mark-seen`.
"""

import argparse
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from tools import project_config
from tools.decisions import GitHubError, _gh
from tools.paths import APP_ROOT, models_root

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


# --- GitHub

_PULLS = """query($owner:String!,$name:String!,$cursor:String){
  repository(owner:$owner,name:$name){
    pullRequests(first:50,after:$cursor,orderBy:{field:UPDATED_AT,direction:DESC}){
      pageInfo{hasNextPage endCursor}
      nodes{number title url state createdAt closedAt updatedAt author{login}
        commits(last:100){nodes{commit{committedDate author{user{login}}}}}
        comments(last:100){nodes{createdAt url body author{login __typename}}}
        reviews(last:100){nodes{state submittedAt url author{login}}}
        head:commits(last:1){nodes{commit{statusCheckRollup{contexts(first:100){nodes{
          __typename ... on CheckRun{name conclusion title completedAt checkSuite{app{databaseId}}}}}}}}}}}}}"""


def _login(who: dict | None) -> str | None:
    return (who or {}).get("login")


def _raw_pr(node: dict) -> dict:
    checks = []
    for head in node["head"]["nodes"]:
        rollup = head["commit"]["statusCheckRollup"] or {"contexts": {"nodes": []}}
        for ctx in rollup["contexts"]["nodes"]:
            if ctx.get("__typename") == "CheckRun" and ctx["completedAt"] and ctx["conclusion"]:
                checks.append({"name": ctx["name"], "app_id": ((ctx["checkSuite"] or {}).get("app") or {}).get("databaseId"),
                               "conclusion": ctx["conclusion"].lower(), "title": ctx["title"] or "",
                               "time": ctx["completedAt"]})
    return {
        "number": node["number"], "title": node["title"], "author": _login(node["author"]),
        "state": "open" if node["state"] == "OPEN" else "closed", "merged": node["state"] == "MERGED",
        "created_at": node["createdAt"], "closed_at": node["closedAt"], "url": node["url"],
        "commits": [{"author": _login((c["commit"]["author"] or {}).get("user")), "time": c["commit"]["committedDate"]}
                    for c in node["commits"]["nodes"]],
        "comments": [{"author": _login(c["author"]), "is_bot": (c["author"] or {}).get("__typename") == "Bot",
                      "is_decision": c["body"].startswith("/decision"), "time": c["createdAt"], "url": c["url"]}
                     for c in node["comments"]["nodes"]],
        "reviews": [{"author": _login(r["author"]), "state": r["state"], "time": r["submittedAt"], "url": r["url"]}
                    for r in node["reviews"]["nodes"] if r["submittedAt"]],
        "checks": checks,
    }


def fetch(repo: str, since: datetime) -> tuple[list[dict], bool]:
    """Pull requests updated since `since`, newest first, at most PR_LIMIT; True if the limit cut it short."""
    owner, name = repo.split("/")
    prs: list[dict] = []
    cursor = None
    while True:
        args = ["graphql", "-f", f"query={_PULLS}", "-f", f"owner={owner}", "-f", f"name={name}"]
        if cursor:
            args += ["-f", f"cursor={cursor}"]
        page = json.loads(_gh(*args))["data"]["repository"]["pullRequests"]
        for node in page["nodes"]:
            if parse_time(node["updatedAt"]) < since:
                return prs, False
            if len(prs) >= PR_LIMIT:
                return prs, True
            prs.append(_raw_pr(node))
        if not page["pageInfo"]["hasNextPage"]:
            return prs, False
        cursor = page["pageInfo"]["endCursor"]


def repo_from_remote(url: str) -> str:
    found = re.search(r"[:/]([^/:]+/[^/:]+?)(?:\.git)?/?$", url.strip())
    if not found:
        raise ValueError(f"cannot read owner/name from {url!r}")
    return found.group(1)


def default_repo() -> str:
    done = subprocess.run(["git", "remote", "get-url", "origin"], cwd=models_root(),
                          capture_output=True, text=True, check=True)
    return repo_from_remote(done.stdout)


def current_login() -> str:
    return _gh("user", "--jq", ".login").strip()


# --- the command

def load_people() -> dict[str, str]:
    return project_config.people()


def require_da(people: dict[str, str], login: str) -> None:
    if {k.lower(): v for k, v in people.items()}.get(login.lower()) != "da":
        raise PermissionError(f"{login} is not a data architect")


def report(prs: list[dict], limit_hit: bool, window: dict, da_logins: set[str]) -> dict:
    return {"window": {k: window[k] for k in ("since", "until", "source")}, "first_run": window["first_run"],
            "pr_limit_hit": limit_hit, "waiting_on_da": waiting_on_da(prs, da_logins),
            "entries": build_entries(prs, parse_time(window["since"]), parse_time(window["until"]))}


def _fail(code: str) -> int:
    print(json.dumps({"error": code}))
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Activity on the pull requests, for the data architect.")
    parser.add_argument("--since", help="ISO-8601 time with offset")
    parser.add_argument("--until", help="ISO-8601 time with offset; default now")
    parser.add_argument("--last-look", action="store_true", help="start at the stored last look")
    parser.add_argument("--mark-seen", metavar="ISO", help="store this time as the last look and stop")
    parser.add_argument("--repo", help="owner/name; default from the models repository's origin")
    args = parser.parse_args(argv)

    people = load_people()
    try:
        require_da(people, current_login())
    except PermissionError:
        return _fail("not_da")
    except GitHubError:
        return _fail("github")

    try:
        if args.mark_seen:
            seen = parse_time(args.mark_seen)
            write_last_look(last_look_path(), seen)
            print(json.dumps({"marked": seen.isoformat()}))
            return 0
        if not (args.last_look or args.since):
            return _fail("no_window")
        look = read_last_look(last_look_path()) if args.last_look else None
        window = resolve_window(args.since, args.until, args.last_look, look, datetime.now(timezone.utc))
    except ValueError:
        return _fail("bad_time")

    try:
        prs, limit_hit = fetch(args.repo or default_repo(), parse_time(window["since"]))
    except GitHubError:
        return _fail("github")
    da = {login for login, role in people.items() if role == "da"}
    print(json.dumps(report(prs, limit_hit, window, da), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
