"""Regenerate models/sqlserver/<database> and lineage/lineage.json from SQL Server. Run by a DA.

Usage: python -m tools.extract [SERVER] [--out DIR | --check]

The databases and their id prefixes are declared in tools/extract/databases.yaml, and the
subject areas in tools/extract/subject_areas.yaml.

By default this overwrites the extracted databases' folders under models/sqlserver in the models
repository (the current directory's repository, or DMC_MODELS_ROOT) and lineage/lineage.json in
the app. Hand edits made since the last extraction are lost.

--out DIR writes models/ and lineage/ under DIR instead and touches neither repository.
--check reads the databases and writes nothing: it reports what would change and how many
foreign keys leave their subject area.

Every database is read before anything is written, so a failure leaves the models as they were.
"""

import argparse
import datetime
import json
import shutil
import sys
from pathlib import Path

import yaml

from tools.extract import catalog
from tools.extract.catalog import ExtractError
from tools.extract.build import (
    PREFIXES, build_lineage, build_manifests, build_models, dump_yaml, leaving_areas,
    load_subject_areas,
)
from tools.paths import APP_ROOT, models_root
from tools.validate import model_errors

HERE = Path(__file__).parent


def write(root: Path, path: str, content: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def report(root: Path, files: dict[str, str], lineage_text: str, leaving: int) -> None:
    """Print what writing `files` would do to `root` and to the app's lineage file."""
    add = [path for path in files if not (root / path).exists()]
    change = [path for path, text in files.items()
              if (root / path).exists() and (root / path).read_text(encoding="utf-8") != text]
    remove = sorted(
        str(path.relative_to(root)).replace("\\", "/")
        for database in PREFIXES for path in (root / "models" / "sqlserver" / database).glob("*.yaml")
        if str(path.relative_to(root)).replace("\\", "/") not in files)
    print(f"models: would add {len(add)}, would change {len(change)}, would remove {len(remove)}, "
          f"{len(files) - len(add) - len(change)} unchanged")
    for label, paths in (("add", add), ("change", change), ("remove", remove)):
        for path in paths[:10]:
            print(f"  {label}: {path}")
        if len(paths) > 10:
            print(f"  {label}: ... and {len(paths) - 10} more")
    current = APP_ROOT / "lineage" / "lineage.json"
    same = current.exists() and current.read_text(encoding="utf-8") == lineage_text
    print("lineage/lineage.json: " + ("unchanged" if same else "would change"))
    print(f"foreign keys leaving their subject area: {leaving}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.extract", description="Extract the models from SQL Server.")
    parser.add_argument("server", nargs="?", default="localhost")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out", metavar="DIR", help="write models/ and lineage/ under DIR; touch nothing else")
    mode.add_argument("--check", action="store_true", help="write nothing; report what would change")
    args = parser.parse_args(argv)

    names = yaml.safe_load((HERE / "logical_names.yaml").read_text(encoding="utf-8"))
    synthetic = json.loads((HERE / "synthetic_lineage.json").read_text(encoding="utf-8"))

    try:
        areas = load_subject_areas()
        catalogs = [catalog.read(args.server, database) for database in PREFIXES]
        files, leaving = {}, 0
        for each in catalogs:
            models = build_models(each, names)
            manifests = build_manifests(each, models, areas.get(each["database"]))
            files.update({path: dump_yaml(item) for path, item in {**models, **manifests}.items()})
            leaving += len(leaving_areas(models, next(iter(manifests.values()))))
            kinds = [model["kind"] for model in models.values()]
            print(f"{each['database']}: {kinds.count('table')} tables, {kinds.count('view')} views")
        errors = model_errors(files)
        if errors:
            print("\n".join(errors[:20]))
            return 1
        lineage = build_lineage(catalogs, synthetic, datetime.date.today())
    except (ExtractError, ValueError) as error:
        print(f"extract: {error}", file=sys.stderr)
        return 1
    lineage_text = json.dumps(lineage, indent=2) + "\n"

    if args.check:
        report(models_root(), files, lineage_text, leaving)
        return 0

    models_target = Path(args.out) if args.out else models_root()
    app_target = Path(args.out) if args.out else APP_ROOT
    for database in PREFIXES:
        shutil.rmtree(models_target / "models" / "sqlserver" / database, ignore_errors=True)
    for path, content in files.items():
        write(models_target, path, content)
    write(app_target, "lineage/lineage.json", lineage_text)
    real = sum(not edge["synthetic"] for edge in lineage["edges"])
    print(f"lineage: {real} real edges, {len(lineage['edges']) - real} synthetic, "
          f"{len(lineage['consumers'])} synthetic consumers")
    print(f"foreign keys leaving their subject area: {leaving}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
