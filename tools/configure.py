"""Write and check the deployment's own settings.

    python -m tools.configure [--answers FILE] [--force] [--models PATH]   write the files
    python -m tools.configure --check [--models PATH]                       report what is missing

Run in the models repository (scripts/configure launches it). It writes only files in that
repository: config/project.yaml, .github/CODEOWNERS and the repo line of app.pin. It never
changes GitHub; `--check` reads GitHub and prints the commands a person runs to fix gaps.
"""

import argparse
import difflib
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

from tools import github_defs, integrations, project_config
from tools.paths import models_root

HEADER = (
    "# Values of this deployment. Read from `main`, never from a pull request; changing it needs a\n"
    "# data architect's approval. Written by scripts/configure; see docs/adopting.md in the app.\n"
)


@dataclass
class Answers:
    org: str
    models_repo: str
    app_repo: str
    da_team: str
    first_da: str
    features: dict = field(default_factory=dict)
    integrations: dict = field(default_factory=dict)  # name -> {"enabled": bool}
    people: dict = field(default_factory=dict)


def _people(a: Answers) -> dict:
    out = {str(k).lower(): v for k, v in a.people.items()}
    out[a.first_da.lower()] = "da"
    return out


def render_project(a: Answers) -> str:
    data = {"org": a.org, "models_repo": a.models_repo, "app_repo": a.app_repo, "da_team": a.da_team,
            "features": dict(a.features),
            "integrations": {name: dict(entry) for name, entry in a.integrations.items()},
            "people": _people(a)}
    return HEADER + yaml.safe_dump(data, sort_keys=False)


def render_codeowners(a: Answers) -> str:
    return f"* @{a.org}/{a.da_team}\n"


def render_pin(existing: str, a: Answers) -> str:
    """The text of app.pin with only the `repo:` line changed."""
    lines, done = existing.splitlines(keepends=True), False
    for i, line in enumerate(lines):
        if line.startswith("repo:"):
            ending = line[len(line.rstrip("\r\n")):]
            lines[i] = f"repo: {a.org}/{a.app_repo}{ending}"
            done = True
    if not done:
        raise ValueError("app.pin has no repo: line")
    return "".join(lines)


def plan(a: Answers, models: Path) -> dict[str, str]:
    """Relative path -> the text the file should have."""
    out = {"config/project.yaml": render_project(a), ".github/CODEOWNERS": render_codeowners(a)}
    pin = Path(models) / "app.pin"
    if pin.is_file():
        out["app.pin"] = render_pin(pin.read_text(encoding="utf-8"), a)
    return out


def diff(planned: dict[str, str], models: Path) -> str:
    """A unified diff of the planned files against the files on disk. Empty when nothing changes."""
    chunks = []
    for rel, new in sorted(planned.items()):
        path = Path(models) / rel
        old = path.read_text(encoding="utf-8") if path.is_file() else ""
        chunks.extend(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                           f"a/{rel}", f"b/{rel}"))
    return "".join(chunks)


# ---- checks ----

PLACEHOLDERS = ("your-org", "your-da-login")
ENVIRONMENT = "trusted"  # the environment the workflows holding the App key and the API key run in


@dataclass
class Finding:
    level: str  # "error" | "warning" | "ok"
    where: str
    message: str
    fix: str | None = None


def check_files(models: Path) -> list[Finding]:
    """What is wrong or missing in the models repository's own files. Reads only."""
    models = Path(models)
    out: list[Finding] = []
    project = models / project_config.PROJECT_FILE
    if not project.is_file():
        return [Finding("error", project_config.PROJECT_FILE, "the file does not exist",
                        "run scripts/configure in the models repository")]
    text = project.read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    for word in PLACEHOLDERS:
        if word in text:
            out.append(Finding("error", project_config.PROJECT_FILE, f"placeholder {word!r} is still there",
                               "run scripts/configure or edit the file"))
    problems = project_config.validate_project(data)
    out.extend(Finding("error", project_config.PROJECT_FILE, p, "run scripts/configure --force or edit the file")
               for p in problems)
    if problems or any(f.level == "error" for f in out):
        return out
    out.append(Finding("ok", project_config.PROJECT_FILE, "valid"))

    wanted = f"* @{data['org']}/{data['da_team']}"
    owners = models / ".github" / "CODEOWNERS"
    rules = [l.strip() for l in owners.read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.lstrip().startswith("#")] if owners.is_file() else []
    if not rules or rules[0].lower() != wanted.lower():
        out.append(Finding("error", ".github/CODEOWNERS", f"the first rule must be {wanted!r}",
                           "run scripts/configure --force"))
    else:
        out.append(Finding("ok", ".github/CODEOWNERS", "names the data architect team"))

    pin = models / "app.pin"
    if pin.is_file():
        repo = next((l.split(":", 1)[1].strip() for l in pin.read_text(encoding="utf-8").splitlines()
                     if l.startswith("repo:")), "")
        if repo.lower() != f"{data['org']}/{data['app_repo']}".lower():
            out.append(Finding("warning", "app.pin", f"repo is {repo}, not {data['org']}/{data['app_repo']}; "
                               "fine when you use the upstream app on purpose", "run scripts/configure --force"))
        else:
            out.append(Finding("ok", "app.pin", "points at the configured app repository"))

    for name, spec in integrations.INTEGRATIONS.items():
        if not integrations.is_enabled(data, name):
            continue
        for workflow in spec.workflows:
            if not (models / ".github/workflows" / workflow).is_file():
                out.append(Finding("warning", ".github/workflows", f"{name} is enabled but {workflow} is missing",
                                   f"restore the workflow or set integrations.{name}.enabled to false"))
    return out


Run = Callable[[list], subprocess.CompletedProcess]


def _gh(args: list) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, capture_output=True, text=True)
    except FileNotFoundError:
        return subprocess.CompletedProcess(args, 127, "", "gh is not installed")


def _names(done: subprocess.CompletedProcess) -> set[str]:
    try:
        return {item["name"] for item in json.loads(done.stdout or "[]")}
    except (ValueError, KeyError, TypeError):
        return set()


def check_github(models: Path, run: Run = _gh) -> list[Finding]:
    """What is missing on GitHub for the configured deployment. Reads only; each gap carries the
    command a person runs to fix it (never a secret value)."""
    models = Path(models)
    data = project_config.load_project(models)
    if project_config.validate_project(data):
        return [Finding("warning", "GitHub", "checks skipped: fix the project file first")]
    if run(["gh", "auth", "status"]).returncode != 0:
        return [Finding("warning", "GitHub", "GitHub-side checks skipped: gh is not installed or not signed in",
                        "gh auth login")]
    org, models_repo, app_repo, team = data["org"], data["models_repo"], data["app_repo"], data["da_team"]
    features = data.get("features") or {}
    out: list[Finding] = []

    if run(["gh", "api", f"orgs/{org}"]).returncode != 0:
        user = run(["gh", "api", f"users/{org}"]).returncode == 0
        why = ("is a personal account; a data architect team needs an organization" if user
               else "was not found on GitHub")
        return [Finding("error", "GitHub", f"{org} {why}", "create an organization at https://github.com/organizations/plan")]
    out.append(Finding("ok", "GitHub", f"organization {org} exists"))
    for repo in (models_repo, app_repo):
        if run(["gh", "api", f"repos/{org}/{repo}"]).returncode != 0:
            out.append(Finding("error", f"{org}/{repo}", "repository not found or not visible",
                               f"gh repo create {org}/{repo} --public"))
        else:
            out.append(Finding("ok", f"{org}/{repo}", "repository exists"))

    base = f"orgs/{org}/teams/{team}"
    if run(["gh", "api", base]).returncode != 0:
        out.append(Finding("error", f"team {team}", "the team does not exist",
                           f"gh api -X POST orgs/{org}/teams -f name={team} -f privacy=closed"))
    else:
        done = run(["gh", "api", f"{base}/members", "--jq", ".[].login"])
        members = {m.strip().lower() for m in done.stdout.splitlines() if m.strip()}
        for login in project_config.da_logins(models):
            if login not in members:
                out.append(Finding("error", f"team {team}", f"{login} is not a member",
                                   f"gh api -X PUT {base}/memberships/{login} -f role=member"))
            else:
                out.append(Finding("ok", f"team {team}", f"{login} is a member"))

    scope = ["-R", f"{org}/{models_repo}"]
    env = ["--env", ENVIRONMENT]
    if run(["gh", "api", f"repos/{org}/{models_repo}/environments/{ENVIRONMENT}"]).returncode != 0:
        out.append(Finding("error", f"environment {ENVIRONMENT}", "the environment does not exist; the workflows that "
                           "hold the App key and the API key run in it",
                           f"gh api -X PUT repos/{org}/{models_repo}/environments/{ENVIRONMENT}"))
    # name -> where the workflows read it: the trusted environment (or the repository), or the repository only
    variables = {"APP_CLIENT_ID": True, "APP_SLUG": False}
    secrets = {"APP_PRIVATE_KEY": True}
    if features.get("ai_review", True):
        secrets["ANTHROPIC_API_KEY"] = True
    for name, spec in integrations.INTEGRATIONS.items():
        if integrations.is_enabled(data, name):
            secrets.update({secret: False for secret in spec.secrets})
    for kind, wanted, word in (("variable", variables, "variables"), ("secret", secrets, "secrets")):
        in_repo = _names(run(["gh", kind, "list", *scope, "--json", "name"]))
        in_env = _names(run(["gh", kind, "list", *scope, *env, "--json", "name"]))
        for name, may_be_in_env in wanted.items():
            if name in in_repo or (may_be_in_env and name in in_env):
                out.append(Finding("ok", word, f"{name} is set"))
                continue
            place = (env if may_be_in_env else [])
            tail = "   (it asks for the value)" if kind == "secret" else ""
            out.append(Finding("error", word, f"repository {kind} {name}" + (f" (in the {ENVIRONMENT} environment)" if may_be_in_env else "") + " is missing",
                               " ".join(["gh", kind, "set", name, *scope, *place]) + tail))
    out.extend(_check_rulesets(models, data, run))
    return out


RULESET_DIR = ".github/rulesets"


def _context(data: dict, run: Run) -> dict | None:
    """The values a ruleset template needs ({{da_team_id}}, {{app_id}}), read from GitHub. None if unknown."""
    org, repo, team = data["org"], data["models_repo"], data["da_team"]
    team_id = run(["gh", "api", f"orgs/{org}/teams/{team}", "--jq", ".id"])
    slug = run(["gh", "variable", "get", "APP_SLUG", "-R", f"{org}/{repo}"])
    if team_id.returncode or slug.returncode:
        return None
    app_id = run(["gh", "api", f"apps/{slug.stdout.strip()}", "--jq", ".id"])
    if app_id.returncode:
        return None
    try:
        return {"da_team_id": int(team_id.stdout.strip()), "app_id": int(app_id.stdout.strip())}
    except ValueError:
        return None


def _templates(models: Path) -> dict[str, dict]:
    folder = Path(models) / RULESET_DIR
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))} if folder.is_dir() else {}


def _check_rulesets(models: Path, data: dict, run: Run) -> list[Finding]:
    templates = _templates(models)
    if not templates:
        return [Finding("warning", RULESET_DIR, "no ruleset definitions to compare with")]
    ctx = _context(data, run)
    if ctx is None:
        return [Finding("warning", RULESET_DIR, "rulesets not compared: the team, the APP_SLUG variable or the app could not be read")]
    org, repo = data["org"], data["models_repo"]
    listed = run(["gh", "api", f"repos/{org}/{repo}/rulesets"])
    try:
        ids = {r["name"]: r["id"] for r in json.loads(listed.stdout or "[]")}
    except (ValueError, KeyError, TypeError):
        ids = {}
    out = []
    for name, template in templates.items():
        wanted = github_defs.render_ruleset(template, ctx)
        file = f"<dir>/{name}.json"
        render = f"python -m tools.configure --render-rulesets <dir>"
        if wanted["name"] not in ids:
            out.append(Finding("error", f"ruleset {wanted['name']}", "the ruleset does not exist",
                               f"{render}, then gh api -X POST repos/{org}/{repo}/rulesets --input {file}"))
            continue
        live = json.loads(run(["gh", "api", f"repos/{org}/{repo}/rulesets/{ids[wanted['name']]}"]).stdout or "{}")
        problems = github_defs.ruleset_diff(live, wanted)
        if problems:
            out.append(Finding("error", f"ruleset {wanted['name']}", "; ".join(problems),
                               f"{render}, then gh api -X PUT repos/{org}/{repo}/rulesets/{ids[wanted['name']]} --input {file}"))
        else:
            out.append(Finding("ok", f"ruleset {wanted['name']}", "matches the definition"))
    return out


def render_rulesets(models: Path, run: Run, out_dir: Path) -> list[Path]:
    """Write each ruleset definition with real ids filled in, ready for `gh api --input`."""
    data = project_config.load_project(models)
    ctx = _context(data, run)
    if ctx is None:
        raise RuntimeError("cannot read the team id or the app id from GitHub (is APP_SLUG set?)")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, template in _templates(models).items():
        path = out_dir / f"{name}.json"
        path.write_text(json.dumps(github_defs.render_ruleset(template, ctx), indent=2) + "\n", encoding="utf-8")
        paths.append(path)
    return paths


def print_findings(findings: list[Finding]) -> None:
    for f in findings:
        print(f"{f.level:<7} {f.where}: {f.message}")
        if f.fix:
            print(f"        fix: {f.fix}")


# ---- the command ----


def _origin(models: Path) -> tuple[str, str]:
    """(org, repo) from the origin remote of the models repository, or two empty texts."""
    done = subprocess.run(["git", "remote", "get-url", "origin"], cwd=models, capture_output=True, text=True)
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?$", done.stdout.strip()) if done.returncode == 0 else None
    return (m.group(1), m.group(2)) if m else ("", "")


def _ask(question: str, default: str | None) -> str:
    shown = f" [{default}]" if default else ""
    reply = input(f"{question}{shown}: ").strip()
    return reply or (default or "")


def _gather(models: Path, ask) -> Answers:
    current = project_config.load_project(models)
    org_o, repo_o = _origin(models)
    people = {k: v for k, v in (current.get("people") or {}).items()}
    first = next((k for k, v in people.items() if v == "da"), "")
    on = lambda reply: reply.strip().lower() in ("y", "yes", "true")
    features = {"ai_review": True, "erd_preview": True}
    chosen = {name: {**((current.get("integrations") or {}).get(name) or {}),
                     "enabled": on(ask(f"Enable the {spec.label}? (y/n)",
                                       "y" if integrations.is_enabled(current, name) else "n"))}
              for name, spec in integrations.INTEGRATIONS.items()}
    return Answers(
        org=ask("GitHub organization or user", current.get("org") or org_o),
        models_repo=ask("Models repository name", current.get("models_repo") or repo_o or "data-models-catalog"),
        app_repo=ask("App repository name", current.get("app_repo") or "data-models-catalog-app"),
        da_team=ask("Data architect team (GitHub team slug)", current.get("da_team") or "data-architects"),
        first_da=ask("First data architect (GitHub login)", first),
        features=features, integrations=chosen, people={k: v for k, v in people.items() if k != first})


def _from_file(path: str) -> Answers:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Answers(org=raw.get("org", ""), models_repo=raw.get("models_repo", ""), app_repo=raw.get("app_repo", ""),
                   da_team=raw.get("da_team", ""), first_da=raw.get("first_da", ""),
                   features=raw.get("features") or {},
                   integrations=raw.get("integrations") or {}, people=raw.get("people") or {})


def main(argv: list[str] | None = None, ask=_ask, github: Run | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write this deployment's settings.")
    parser.add_argument("--answers", help="YAML file with the answers; no prompts")
    parser.add_argument("--force", action="store_true", help="overwrite values that differ")
    parser.add_argument("--models", help="the models repository (default: the current one)")
    parser.add_argument("--check", action="store_true", help="report what is missing; write nothing")
    parser.add_argument("--render-rulesets", metavar="DIR", help="write the ruleset definitions with real ids to DIR")
    parser.add_argument("--no-github", action="store_true", help="with --check: skip the GitHub-side checks")
    args = parser.parse_args(argv)
    models = Path(args.models) if args.models else models_root()

    if args.render_rulesets:
        try:
            for path in render_rulesets(models, github or _gh, Path(args.render_rulesets)):
                print(f"wrote {path}")
        except RuntimeError as error:
            print(f"error: {error}", file=sys.stderr)
            return 2
        return 0

    if args.check:
        gh_run = None if args.no_github else (github or _gh)
        findings = check_files(models) + (check_github(models, gh_run) if gh_run else [])
        print_findings(findings)
        return 1 if any(f.level == "error" for f in findings) else 0

    a = _from_file(args.answers) if args.answers else _gather(models, ask)
    problems = project_config.validate_project(yaml.safe_load(render_project(a)))
    if not a.first_da.strip():
        problems.append("first_da: must be a GitHub login")
    if problems:
        for p in problems:
            print(f"error: {p}", file=sys.stderr)
        return 2

    planned = plan(a, models)
    changes = diff(planned, models)
    if not changes:
        print("Nothing to change.")
        return 0
    if (models / "config" / "project.yaml").is_file() and not args.force:
        print(changes)
        print("config/project.yaml already has different values; nothing written. Use --force to overwrite.")
        return 1
    for rel, text in planned.items():
        path = models / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
        print(f"wrote {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
