"""One-off migration of the models repository from models/<database>/<schema>/<name>.yaml
to models/<platform>/<database>/<schema>.<name>.yaml with a model.yaml manifest.

Usage: python -m tools.migrate_layout MODELS_ROOT [--lineage FILE]

Per table: subject_area leaves the table (the manifest lists ids per area),
physical.platform leaves (the folder names it), and logical.description becomes a
top-level description on the object and on each attribute.
Lineage: FQN (Database.Schema.Name) keys become object ids. Pass --lineage to
rewrite that file in place; it needs the old models, so it runs before the delete.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

from tools.extract.build import dump_yaml
from tools.layout import MANIFEST


def _dump(data: dict) -> str:
    """In the style the extractor writes, so a migrated file differs only where it must."""
    return dump_yaml(data)


def _split_logical(item: dict) -> dict:
    """Same key order, with logical reduced to its name and description following it."""
    out = {}
    for key, value in item.items():
        if key == "logical":
            out["logical"] = {k: v for k, v in value.items() if k != "description"}
            if "description" in value:
                out["description"] = value["description"]
        else:
            out[key] = value
    return out


def _migrate_table(table: dict) -> dict:
    new = _split_logical({k: v for k, v in table.items() if k != "subject_area"})
    new["physical"] = {k: v for k, v in table["physical"].items() if k != "platform"}
    if "attributes" in new:
        new["attributes"] = [_split_logical(a) for a in new["attributes"]]
    return new


def migrate_models(files: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    manifests: dict[str, dict] = {}
    for text in files.values():
        table = yaml.safe_load(text)
        physical = table["physical"]
        folder = f"models/{physical['platform']}/{physical['database']}"
        out[f"{folder}/{physical['schema']}.{physical['name']}.yaml"] = _dump(_migrate_table(table))
        manifest = manifests.setdefault(folder, {"platform": physical["platform"], "subject_areas": {}})
        if table.get("subject_area"):
            manifest["subject_areas"].setdefault(table["subject_area"], []).append(table["id"])
    for folder, manifest in manifests.items():
        manifest["subject_areas"] = {area: sorted(ids) for area, ids in manifest["subject_areas"].items()}
        out[f"{folder}/{MANIFEST}"] = _dump(manifest)
    return out


def migrate_lineage(lineage: dict, old_models: dict[str, dict]) -> dict:
    ids = {f"{m['physical']['database']}.{m['physical']['schema']}.{m['physical']['name']}": m["id"]
           for m in old_models.values()}
    missing: list[str] = []

    def convert(fqn: str) -> str:
        if fqn not in ids:
            missing.append(fqn)
        return ids.get(fqn, fqn)

    out = dict(lineage)
    out["edges"] = [{**e, "from": convert(e["from"]), "to": convert(e["to"])} for e in lineage.get("edges", [])]
    out["consumers"] = [{**c, "reads": convert(c["reads"])} for c in lineage.get("consumers", [])]
    if missing:
        raise ValueError("no model for lineage name(s): " + ", ".join(sorted(set(missing))))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.migrate_layout")
    parser.add_argument("root", type=Path)
    parser.add_argument("--lineage", type=Path)
    args = parser.parse_args(argv)

    models_dir = args.root / "models"
    old_paths = sorted(models_dir.rglob("*.yaml"))
    old = {p.relative_to(args.root).as_posix(): p.read_text(encoding="utf-8") for p in old_paths}
    new = migrate_models(old)
    if args.lineage:
        parsed = {path: yaml.safe_load(text) for path, text in old.items()}
        data = json.loads(args.lineage.read_text(encoding="utf-8"))
        args.lineage.write_text(json.dumps(migrate_lineage(data, parsed), indent=2) + "\n", encoding="utf-8")
    for path in old_paths:
        path.unlink()
    for path, text in new.items():
        target = args.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    for folder in sorted((p for p in models_dir.rglob("*") if p.is_dir()), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()
    return 0


if __name__ == "__main__":
    sys.exit(main())
