"""The deployment's own values: organization, repositories, people, features.

They live in config/project.yaml in the models repository (read from its checked-out
`main` in CI, never from a pull request). While a deployment has no such file, people
come from the app's config/people.yaml.
"""

from pathlib import Path

import yaml

from tools.paths import APP_ROOT, models_root

PROJECT_FILE = "config/project.yaml"
ROLES = ("da", "project")
FALLBACK = APP_ROOT / "config" / "people.yaml"
FEATURES = ("ai_review", "erd_preview")


def load_project(models: Path | None = None) -> dict:
    """The parsed project file, or {} when the models repository has none."""
    path = Path(models or models_root()) / PROJECT_FILE
    if not path.is_file():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def validate_project(data: dict) -> list[str]:
    """Human-readable problems with a project file, each naming its key. [] when valid."""
    problems = []
    for key in ("org", "models_repo", "app_repo", "da_team"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{key}: must be a non-empty text")
        elif "/" in value:
            problems.append(f"{key}: must not contain a slash (got {value!r})")
    features = data.get("features") or {}
    for name, value in features.items():
        if name == "telegram":
            continue  # reported by integrations.problems with the new place to put it
        if name not in FEATURES:
            problems.append(f"features.{name}: unknown feature (known: {', '.join(FEATURES)})")
        elif not isinstance(value, bool):
            problems.append(f"features.{name}: must be true or false")
    from tools import integrations  # late: integrations reads this module
    problems.extend(integrations.problems(data))
    people = data.get("people") or {}
    seen = {}
    for login, role in people.items():
        if role not in ROLES:
            problems.append(f"people.{login}: role must be one of {', '.join(ROLES)} (got {role!r})")
        low = str(login).lower()
        if low in seen:
            problems.append(f"people.{login}: login listed twice (also as {seen[low]})")
        seen[low] = login
    if "da" not in people.values():
        problems.append("people: no data architect (role da) listed")
    return problems


def people(models: Path | None = None) -> dict[str, str]:
    """login (lower case) -> role, from the project file, else from the app's fallback file."""
    listed = load_project(models).get("people")
    if not listed:
        listed = yaml.safe_load(FALLBACK.read_text(encoding="utf-8")) or {}
    return {str(login).lower(): role for login, role in listed.items()}


def da_logins(models: Path | None = None) -> list[str]:
    return [login for login, role in people(models).items() if role == "da"]


def is_da(login: str | None, models: Path | None = None) -> bool:
    return bool(login) and people(models).get(login.lower()) == "da"
