"""Tag catalog/export.json into catalog/columns.json, the file the checks read.

Usage: python -m tools.catalog_tag

Works in the models repository. For each column the first of these decides: a DA
override in catalog/overrides.yaml; a matching policy pattern; the default, Internal
with no category. Needs no database. columns.json is never edited by hand.
"""

import json
import sys

import yaml

from tools.catalog import entry_key, key
from tools.classification import CATEGORIES, LEVELS, classify_name, load_patterns
from tools.paths import models_root

OVERRIDES = "catalog/overrides.yaml"
EXPORT = "catalog/export.json"
COLUMNS = "catalog/columns.json"
NAMES = ("service", "database", "schema", "table", "column")


def _check(override: dict) -> None:
    if not isinstance(override, dict) or not all(isinstance(override.get(f), str) for f in NAMES):
        raise ValueError(f"override lacks its column names: {override!r}")
    name = override["column"]
    if override.get("level") not in LEVELS:
        raise ValueError(f"override {name}: level must be one of {', '.join(LEVELS)}")
    if override.get("category") is not None and override["category"] not in CATEGORIES:
        raise ValueError(f"override {name}: unknown category {override['category']!r}")
    if not str(override.get("reason") or "").strip():
        raise ValueError(f"override {name}: a reason is required")


def tag(export: dict, overrides: list[dict], patterns: dict) -> dict:
    for override in overrides:
        _check(override)
    by_key = {}
    for o in overrides:
        k = key(*(o[f] for f in NAMES))
        if k in by_key:
            raise ValueError(f"two overrides name the same column: {'.'.join(o[f] for f in NAMES[1:])}")
        by_key[k] = o
    known = {entry_key(c) for c in export["columns"]}
    gone = [".".join(o[f] for f in NAMES[1:]) for k, o in by_key.items() if k not in known]
    if gone:
        raise ValueError("overrides name columns that are not in the export: " + ", ".join(gone))
    columns = []
    for c in export["columns"]:
        override = by_key.get(entry_key(c))
        if override:
            decided = (override["level"], override.get("category"), "override")
        elif (hit := classify_name(c["schema"], c["table"], c["column"], patterns)):
            decided = (hit[0], hit[1], "pattern")
        else:
            decided = ("Internal", None, "default")
        columns.append({**c, "level": decided[0], "category": decided[1], "decided_by": decided[2]})
    columns.sort(key=entry_key)
    return {"exported_at": export["exported_at"], "columns": columns}


def main() -> int:
    root = models_root()
    try:
        data = json.loads((root / EXPORT).read_text(encoding="utf-8"))
        path = root / OVERRIDES
        overrides = (yaml.safe_load(path.read_text(encoding="utf-8")) or []) if path.exists() else []
        result = tag(data, overrides, load_patterns())
    except (OSError, ValueError, KeyError, yaml.YAMLError) as error:
        print(f"Not tagged: {error}")
        return 1
    (root / COLUMNS).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n",
                                encoding="utf-8", newline="\n")
    counts = {}
    for c in result["columns"]:
        counts[c["decided_by"]] = counts.get(c["decided_by"], 0) + 1
    print(f"{len(result['columns'])} columns written to {COLUMNS} ({counts})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
