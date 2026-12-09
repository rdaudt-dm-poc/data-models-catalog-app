"""One-off migration: put the platform in every object, column and relationship id.

    <prefix>.<...>  ->  <platform>.<prefix>.<...>

and add a `prefix` field to each model.yaml, right after `platform`.

Usage: python -m tools.migrate_ids MODELS_ROOT [--lineage FILE ...] [--exceptions FILE]

MODELS_ROOT is the directory that contains models/. Safe to run twice: ids that
already start with their platform are left alone.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

from tools.extract.build import dump_yaml
from tools.layout import MANIFEST


def new_id(old: str, platform: str, prefixes: set[str]) -> str:
    if old.split(".", 1)[0] in prefixes and not old.startswith(f"{platform}."):
        return f"{platform}.{old}"
    return old


def _migrate_object(obj: dict, fix) -> dict:
    out = dict(obj)
    if "id" in out:
        out["id"] = fix(out["id"])
    if "depends_on" in out:
        out["depends_on"] = [fix(i) for i in out["depends_on"]]
    if "attributes" in out:
        out["attributes"] = [{**a, "id": fix(a["id"])} if "id" in a else a for a in out["attributes"]]
    if "relationships" in out:
        rels = []
        for r in out["relationships"]:
            r = dict(r)
            for key in ("id", "to"):
                if key in r:
                    r[key] = fix(r[key])
            rels.append(r)
        out["relationships"] = rels
    return out


def _read_mapping(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a YAML mapping, found {type(data).__name__}")
    return data


def migrate_models(root: Path) -> dict[str, str]:
    # Pass 1: read and validate every model, so a refusal changes nothing on disk.
    loaded = []
    prefixes: dict[str, str] = {}
    for model in sorted(p for p in (root / "models").glob("*/*") if p.is_dir()):
        platform = model.parent.name
        manifest_path = model / MANIFEST
        manifest = _read_mapping(manifest_path) if manifest_path.exists() else {}
        files = {p: _read_mapping(p) for p in sorted(model.glob("*.yaml")) if p.name != MANIFEST}
        found = sorted({
            (d["id"][len(platform) + 1:] if d["id"].startswith(f"{platform}.") else d["id"]).split(".", 1)[0]
            for d in files.values() if d.get("id")})
        prefix = manifest.get("prefix")
        if prefix is None:
            if len(found) != 1:
                raise ValueError(f"model {model.name}: expected one id prefix, found {found}")
            prefix = found[0]
        elif found != [prefix] and found:
            raise ValueError(f"model {model.name}: expected id prefix {prefix}, found {found}")
        prefixes[prefix] = platform
        loaded.append((manifest_path, manifest, files, prefix))

    def fix(value: str) -> str:
        platform = prefixes.get(value.split(".", 1)[0])
        return new_id(value, platform, set(prefixes)) if platform else value

    # Pass 2: rewrite with the full prefix map, so cross-model references follow too.
    for manifest_path, manifest, files, prefix in loaded:
        for path, data in files.items():
            path.write_text(dump_yaml(_migrate_object(data, fix)), encoding="utf-8")
        new_manifest: dict = {}
        for key, value in manifest.items():
            if key == "prefix":
                continue
            new_manifest[key] = value
            if key == "platform":
                new_manifest["prefix"] = prefix
        if "prefix" not in new_manifest:
            new_manifest = {"prefix": prefix, **new_manifest}
        if "subject_areas" in new_manifest:
            new_manifest["subject_areas"] = {
                area: [fix(i) for i in ids] for area, ids in new_manifest["subject_areas"].items()}
        manifest_path.write_text(dump_yaml(new_manifest), encoding="utf-8")
    return prefixes


def migrate_data(prefixes: dict[str, str], lineage: Path | None, exceptions: Path | None) -> None:
    def fix(value: str) -> str:
        platform = prefixes.get(value.split(".", 1)[0])
        return new_id(value, platform, set(prefixes)) if platform else value

    if lineage:
        data = json.loads(lineage.read_text(encoding="utf-8"))
        data["edges"] = [{**e, "from": fix(e["from"]), "to": fix(e["to"])} for e in data.get("edges", [])]
        data["consumers"] = [{**c, "reads": fix(c["reads"])} for c in data.get("consumers", [])]
        lineage.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if exceptions:
        text = exceptions.read_text(encoding="utf-8")
        header = []
        for line in text.splitlines():
            if not line.startswith("#"):
                break
            header.append(line)
        items = yaml.safe_load(text) or []
        for item in items:
            element = item.get("element")
            if element and not element.startswith("*"):
                item["element"] = fix(element)
        body = yaml.safe_dump(items, sort_keys=False, allow_unicode=True, width=1000)
        exceptions.write_text("".join(h + "\n" for h in header) + body, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.migrate_ids")
    parser.add_argument("root", type=Path)
    parser.add_argument("--lineage", type=Path, action="append", default=[])
    parser.add_argument("--exceptions", type=Path)
    args = parser.parse_args(argv)
    prefixes = migrate_models(args.root)
    for lineage in args.lineage:
        migrate_data(prefixes, lineage, None)
    if args.exceptions:
        migrate_data(prefixes, None, args.exceptions)
    return 0


if __name__ == "__main__":
    sys.exit(main())
