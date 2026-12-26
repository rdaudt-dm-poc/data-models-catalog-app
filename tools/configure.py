"""Write and check the deployment's own settings.

    python -m tools.configure [--answers FILE] [--force] [--models PATH]   write the files
    python -m tools.configure --check [--models PATH]                       report what is missing

Run in the models repository (scripts/configure launches it). It writes only files in that
repository: config/project.yaml, .github/CODEOWNERS and the repo line of app.pin. It never
changes GitHub; `--check` reads GitHub and prints the commands a person runs to fix gaps.
"""

import difflib
from dataclasses import dataclass, field
from pathlib import Path

import yaml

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
