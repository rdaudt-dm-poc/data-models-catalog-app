"""Write and check the deployment's own settings.

    python -m tools.configure [--answers FILE] [--force] [--models PATH]   write the files
    python -m tools.configure --check [--models PATH]                       report what is missing

Run in the models repository (scripts/configure launches it). It writes only files in that
repository: config/project.yaml, .github/CODEOWNERS and the repo line of app.pin. It never
changes GitHub; `--check` reads GitHub and prints the commands a person runs to fix gaps.
"""

import argparse
import difflib
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from tools import project_config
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
    people: dict = field(default_factory=dict)


def _people(a: Answers) -> dict:
    out = {str(k).lower(): v for k, v in a.people.items()}
    out[a.first_da.lower()] = "da"
    return out


def render_project(a: Answers) -> str:
    data = {"org": a.org, "models_repo": a.models_repo, "app_repo": a.app_repo, "da_team": a.da_team,
            "features": dict(a.features), "people": _people(a)}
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

    if (data.get("features") or {}).get("telegram") and not (models / ".github/workflows/notify-pr.yml").is_file():
        out.append(Finding("warning", ".github/workflows", "telegram is enabled but notify-pr.yml is missing",
                           "restore the notify workflows from the template or set telegram to false"))
    return out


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
    features = {"ai_review": True, "erd_preview": True,
                "telegram": on(ask("Enable the demo-only Telegram notifications? (y/n)",
                                   "y" if (current.get("features") or {}).get("telegram") else "n"))}
    return Answers(
        org=ask("GitHub organization or user", current.get("org") or org_o),
        models_repo=ask("Models repository name", current.get("models_repo") or repo_o or "data-models-catalog"),
        app_repo=ask("App repository name", current.get("app_repo") or "data-models-catalog-app"),
        da_team=ask("Data architect team (GitHub team slug)", current.get("da_team") or "data-architects"),
        first_da=ask("First data architect (GitHub login)", first),
        features=features, people={k: v for k, v in people.items() if k != first})


def _from_file(path: str) -> Answers:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Answers(org=raw.get("org", ""), models_repo=raw.get("models_repo", ""), app_repo=raw.get("app_repo", ""),
                   da_team=raw.get("da_team", ""), first_da=raw.get("first_da", ""),
                   features=raw.get("features") or {}, people=raw.get("people") or {})


def main(argv: list[str] | None = None, ask=_ask) -> int:
    parser = argparse.ArgumentParser(description="Write this deployment's settings.")
    parser.add_argument("--answers", help="YAML file with the answers; no prompts")
    parser.add_argument("--force", action="store_true", help="overwrite values that differ")
    parser.add_argument("--models", help="the models repository (default: the current one)")
    parser.add_argument("--check", action="store_true", help="report what is missing; write nothing")
    args = parser.parse_args(argv)
    models = Path(args.models) if args.models else models_root()

    if args.check:
        findings = check_files(models)
        print_findings(findings)
        print("GitHub-side checks: not run")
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
