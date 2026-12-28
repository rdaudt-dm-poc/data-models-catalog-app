"""Dump the SQL Server data dictionary to catalog/export.json. Run by a DA; read-only.

Usage: python -m tools.catalog_export [SERVER]     (default: localhost)

Works in the models repository (the current directory's, or DMC_MODELS_ROOT). Every
database in tools/extract/databases.yaml is read before anything is written. The
export holds names, types and descriptions only, no classification: that is added
by `python -m tools.catalog_tag`.
"""

import datetime
import json
import sys
from pathlib import Path

import yaml

from tools.catalog import entry_key
from tools.extract import catalog as source
from tools.extract.build import SERVICE, type_text
from tools.extract.catalog import ExtractError
from tools.paths import models_root

DATABASES = Path(__file__).parent / "extract" / "databases.yaml"
EXPORT = "catalog/export.json"


def export(catalogs: list[dict], today: str) -> dict:
    """What `extract.catalog.read` returned for each database, as one sorted column list."""
    columns = []
    for read in catalogs:
        if not read["objects"]:
            raise ValueError(f"{read['database']} has no tables or views")
        for obj in read["objects"]:
            for c in obj["columns"]:
                columns.append({
                    "service": SERVICE, "database": read["database"], "schema": obj["schema"],
                    "table": obj["name"], "column": c["name"],
                    "type": type_text(c["type"], c["max_length"], c["precision"], c["scale"]),
                    "nullable": bool(c["nullable"]), "description": (c["description"] or "").strip()})
    columns.sort(key=entry_key)
    return {"exported_at": today, "columns": columns}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    server = args[0] if args else "localhost"
    try:
        databases = list(yaml.safe_load(DATABASES.read_text(encoding="utf-8")))
        result = export([source.read(server, d) for d in databases], datetime.date.today().isoformat())
    except (ExtractError, ValueError) as error:
        print(error)
        return 1
    target = models_root() / EXPORT
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(result['columns'])} columns written to {EXPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
