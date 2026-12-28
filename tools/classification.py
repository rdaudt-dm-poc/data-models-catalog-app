"""The data classification policy as code: levels, categories and name patterns.

The policy is standards/data-classification-policy.md; the patterns are in
standards/data-classification-patterns.yaml. A name match is a hint for a data
architect, never a verdict.
"""

from fnmatch import fnmatchcase
from pathlib import Path

import yaml

from tools.paths import APP_ROOT

PATTERNS = APP_ROOT / "standards" / "data-classification-patterns.yaml"
LEVELS = ("Public", "Internal", "Confidential", "Restricted")
CATEGORIES = ("Identity", "Contact", "GovernmentID", "Credential", "PaymentCard",
              "Compensation", "Demographic", "Health", "FreeText", "Online")


def load_patterns(path: Path = PATTERNS) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _hit(globs, full: str) -> bool:
    return any(fnmatchcase(full, g.lower()) for g in globs or [])


def classify_name(schema: str, table: str, column: str, patterns: dict) -> tuple[str, str | None] | None:
    """(level, category) from the names alone, or None when no pattern matches."""
    full = f"{schema}.{table}.{column}".lower()
    found: list[tuple[str, str | None]] = []
    for category, entry in patterns["categories"].items():
        if _hit(entry["match"], full) and not _hit(entry.get("not"), full):
            found.append((entry["level"], category))
    for level, globs in patterns.get("levels", {}).items():
        if _hit(globs, full):
            found.append((level, None))
    if not found:
        return None
    return max(found, key=lambda f: LEVELS.index(f[0]))  # max keeps the first of equals
