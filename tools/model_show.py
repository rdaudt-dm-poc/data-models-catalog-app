"""Show tables as they are on disk right now.

Usage: python -m tools.model_show [PATTERN ...] [--model FOLDER]

Each column shows its data classification from the catalog: "[Confidential, Contact]",
"[Internal]" or "[not catalogued]" (new, renamed or missing from the export; that does
not mean no personal data). Nothing is predicted here.

PATTERN matches the table name, "schema.name" or the id (case-insensitive,
`*` allowed); no pattern shows every table. Reads the files in the working tree
every time, so it also shows what a person changed in the ERD editor or in
another tool. Ends with the model files that differ from the last commit.
"""

import argparse
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path

from tools import yamlio
from tools.layout import is_manifest, model_dir
from tools import tags
from tools.paths import models_root


def load(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted((root / "models").rglob("*.yaml")) if p.is_file()}


def _matches(table: dict, patterns: list[str]) -> bool:
    if not patterns:
        return True
    phys = table.get("physical") or {}
    names = {str(table.get("id", "")), str(phys.get("name", "")),
             f"{phys.get('schema', '')}.{phys.get('name', '')}"}
    return any(fnmatchcase(n.lower(), p.lower()) for p in patterns for n in names)


def render(files: dict[str, str], patterns: list[str], model: str | None = None, catalog=None) -> str:
    manifests = {model_dir(p): yamlio.load(t) for p, t in files.items() if is_manifest(p)}
    out = []
    for path, text in files.items():
        if is_manifest(path) or (model and model_dir(path) != model.rstrip("/")):
            continue
        table = yamlio.load(text)
        if not isinstance(table, dict) or not _matches(table, patterns):
            continue
        phys = table.get("physical") or {}
        areas = sorted(a for a, ids in ((manifests.get(model_dir(path)) or {}).get("subject_areas") or {}).items()
                       if table.get("id") in (ids or []))
        key = set((table.get("keys") or {}).get("primary") or [])
        out.append(f"{phys.get('schema', '')}.{phys.get('name', '')} ({table.get('kind', 'table')})  "
                   f"{table.get('id')}  [{path}]")
        out.append(f"  owner: {table.get('owner', '')}; areas: {', '.join(areas) or 'none'}")
        out.append(f"  description: {table.get('description') or '(none)'}")
        for a in table.get("attributes") or []:
            p = a.get("physical") or {}
            flags = ("PK " if p.get("name") in key else "") + ("null" if p.get("nullable", True) else "not null")
            label = f" [{tags.text(tags.column_tag(catalog, table, a))}]" if catalog is not None else ""
            out.append(f"  - {p.get('name')} {p.get('type')} {flags}{label}: {a.get('description') or '(no description)'}")
        for r in table.get("relationships") or []:
            cols = ", ".join(f"{k}->{v}" for k, v in (r.get("columns") or {}).items())
            out.append(f"  rel -> {r.get('to')} ({r.get('cardinality', '')}) {cols}")
        out.append("")
    return "\n".join(out) if out else "No table matches.\n"


def uncommitted(root: Path) -> str:
    done = subprocess.run(["git", "status", "--short", "--", "models"], cwd=root,
                          capture_output=True, text=True)
    lines = done.stdout.strip().splitlines() if done.returncode == 0 else []
    return ("Model files changed since the last commit:\n" + "\n".join(lines) if lines
            else "No model file differs from the last commit.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pattern", nargs="*")
    parser.add_argument("--model", help="a model folder, like models/sqlserver/AdventureWorks2019")
    args = parser.parse_args()
    root = models_root()
    catalog = tags.load_optional(root)
    print(render(load(root), args.pattern, args.model, catalog))
    print(f"Data classification from the catalog exported {catalog.exported_at}; "
          "[not catalogued] is not the same as no personal data." if catalog
          else "No data catalog: classification is not shown.")
    print()
    print(uncommitted(root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
