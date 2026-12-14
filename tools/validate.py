"""Integrity checks for model files. File content is data: never executed.

Usage: python -m tools.validate HEAD_SHA

All model files at HEAD_SHA are checked, not only changed ones, so that a
deleted or renamed object cannot leave a reference behind. Each table or view is
checked against the schema of its platform (the folder under models/), each
model.yaml against the manifest schema.
"""

import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

from tools import yamlio
from tools.check_parse import model_files, parse_message
from tools.layout import MANIFEST, file_stem, is_manifest, model_dir, platform_of
from tools.platforms import Platform, load_platforms

MANIFEST_SCHEMA = Path(__file__).parent.parent / "schema" / "manifest.schema.json"


def _schema_errors(validator, path: str, data) -> list[str]:
    return [f"{path}: {error.json_path}: {error.message[:300]}" for error in validator.iter_errors(data)]


def _manifest_errors(path: str, manifest: dict, objects: set[str]) -> list[str]:
    errors = []
    folder_platform = platform_of(path)
    if manifest["platform"] != folder_platform:
        errors.append(f"{path}: platform is {manifest['platform']} but the model is in "
                      f"models/{folder_platform}/")
    for area, ids in (manifest.get("subject_areas") or {}).items():
        seen = set()
        for identifier in ids:
            if identifier in seen:
                errors.append(f"{path}: subject area {area} lists {identifier} twice")
            elif identifier not in objects:
                errors.append(f"{path}: subject area {area} lists {identifier}, "
                              "which is not a table or view of this model")
            seen.add(identifier)
    return errors


def _prefix_errors(path: str, prefix: str, declared: list[tuple[str, str]],
                   prefixes: dict[tuple[str, str], str]) -> list[str]:
    """Every id of the model starts with <platform>.<prefix>.; no two models share a prefix on a platform.

    The platform is the folder the model is in, not what the manifest says (a mismatch is
    reported on its own). Only the start is checked: the rest of an id is the platform's concern.
    """
    platform = platform_of(path)
    errors = []
    other = prefixes.setdefault((platform, prefix), path)
    if other != path:
        errors.append(f"{path}: prefix {prefix} is already used by {other} on {platform}")
    start = f"{platform}.{prefix}."
    errors += [f"{file}: id {identifier} must start with {start}"
               for file, identifier in declared if not identifier.startswith(start)]
    return errors


def model_errors(files: dict[str, str], platforms: dict[str, Platform] | None = None) -> list[str]:
    """Map of path -> content for every file under models/; one message per problem.

    platforms defaults to the registry under platforms/.
    """
    if platforms is None:
        platforms = load_platforms()
    manifest_validator = Draft202012Validator(json.loads(MANIFEST_SCHEMA.read_text(encoding="utf-8")))
    validators: dict[str, Draft202012Validator] = {}
    errors = [f"{path}: only .yaml files belong under models/"
              for path in files if not path.endswith(".yaml")]
    unknown_platforms: set[str] = set()
    ids: dict[str, str] = {}             # id -> path that declares it
    folder_of: dict[str, str] = {}       # id -> model folder
    objects: dict[str, set[str]] = {}    # model folder -> ids of its tables and views
    manifests: dict[str, tuple[str, dict]] = {}
    references: list[tuple[str, str]] = []
    declared_by_folder: dict[str, list[tuple[str, str]]] = {}  # model folder -> (path, id)

    for path, content in sorted(files.items()):
        if not path.endswith(".yaml"):
            continue
        folder = model_dir(path)
        if folder is None:
            errors.append(f"{path}: a model file belongs at models/<platform>/<model>/<file>.yaml")
            continue
        platform = platforms.get(platform_of(path))
        if platform is None:
            unknown_platforms.add(platform_of(path))
            continue
        try:
            data = yamlio.load(content)
        except Exception as error:  # same catch as parse_errors: the loader also raises ValueError, RecursionError
            errors.append(parse_message(path, error))
            if is_manifest(path):
                manifests[folder] = (path, None)
            else:
                objects.setdefault(folder, set())
            continue

        if is_manifest(path):
            invalid = _schema_errors(manifest_validator, path, data)
            errors += invalid
            manifests[folder] = (path, None if invalid else data)
            continue

        objects.setdefault(folder, set())
        validator = validators.setdefault(platform.id, Draft202012Validator(platform.schema))
        invalid = _schema_errors(validator, path, data)
        errors += invalid
        if not isinstance(data, dict):
            continue

        declared = [data.get("id")]
        if not invalid:
            if isinstance(data["id"], str):
                objects[folder].add(data["id"])
            try:
                expected = file_stem(platform, data) + ".yaml"
            except (KeyError, IndexError, ValueError):
                expected = None
                errors.append(f"{path}: the file name cannot be built from {platform.file_stem}")
            if expected and path.rsplit("/", 1)[1] != expected:
                errors.append(f"{path}: the file of this {data['kind']} must be named {expected}")
            relationships = data.get("relationships", [])
            declared += [item["id"] for item in data["attributes"] + relationships]
            references += [(path, r["to"]) for r in relationships]
            references += [(path, target) for target in data.get("depends_on", [])]
        for identifier in declared:
            if not isinstance(identifier, str):
                continue
            declared_by_folder.setdefault(folder, []).append((path, identifier))
            if identifier in ids:
                errors.append(f"{path}: id {identifier} is already used in {ids[identifier]}")
            ids.setdefault(identifier, path)
            folder_of.setdefault(identifier, folder)

    known = ", ".join(sorted(platforms)) or "none"
    errors += [f"models/{name}/: {name} is not a known platform (known: {known})"
               for name in sorted(unknown_platforms)]
    for folder in sorted(objects.keys() - manifests.keys()):
        errors.append(f"{folder}: the model has no {MANIFEST}")
    prefixes: dict[tuple[str, str], str] = {}  # (platform, prefix) -> manifest path
    for folder, (path, manifest) in sorted(manifests.items()):
        if manifest is not None:
            errors += _manifest_errors(path, manifest, objects.get(folder, set()))
            errors += _prefix_errors(path, manifest["prefix"], declared_by_folder.get(folder, []), prefixes)
    for path, target in references:
        if target not in ids:
            errors.append(f"{path}: refers to {target}, which no model defines")
        elif folder_of[target] != model_dir(path):
            errors.append(f"{path}: refers to {target}, which is in another model")
    return errors


def main() -> int:
    files = model_files(sys.argv[1])
    errors = model_errors(files)
    print(f"Checked {len(files)} model file(s), {len(errors)} problem(s).")
    for error in errors:
        print(ascii(error))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
