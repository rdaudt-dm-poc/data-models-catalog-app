"""The platform registry: which target platforms the models can be written for.

Each folder under platforms/ is one platform: platform.yaml (id, name, aliases,
namespace, file_stem), schema.json and guidance.md. The folder name is the id.

Usage: python -m tools.platforms list | resolve TEXT | guidance ID

list and resolve print {"matches": [...]}; guidance prints the guidance text.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

from tools.paths import APP_ROOT

PLATFORMS_DIR = APP_ROOT / "platforms"


@dataclass(frozen=True)
class Platform:
    id: str
    name: str
    aliases: tuple[str, ...]
    namespace: list[str]
    file_stem: str
    schema: dict
    guidance: str

    def terms(self) -> set[str]:
        return {term.lower() for term in (self.id, self.name, *self.aliases)}


def _read_platform(folder: Path) -> Platform:
    meta = yaml.safe_load((folder / "platform.yaml").read_text(encoding="utf-8")) or {}
    if meta.get("id") != folder.name:
        raise ValueError(f"{folder.name}: platform.yaml id must equal the folder name, not {meta.get('id')!r}")
    namespace = meta.get("namespace") or []
    if not isinstance(namespace, list) or not all(isinstance(part, str) for part in namespace):
        raise ValueError(f"{folder.name}: platform.yaml namespace must be a list of physical field names, "
                         f"not {namespace!r}")
    return Platform(
        id=meta["id"],
        name=meta["name"],
        aliases=tuple(meta.get("aliases") or ()),
        namespace=namespace,
        file_stem=meta.get("file_stem", "{name}"),
        schema=json.loads((folder / "schema.json").read_text(encoding="utf-8")),
        guidance=(folder / "guidance.md").read_text(encoding="utf-8"),
    )


def load_platforms(directory: Path = PLATFORMS_DIR) -> dict[str, Platform]:
    """Every platform folder under directory, keyed by id. A missing directory is an error."""
    found = [_read_platform(folder) for folder in sorted(Path(directory).iterdir()) if folder.is_dir()]
    return {platform.id: platform for platform in found}


def resolve(text: str, platforms: dict[str, Platform]) -> list[str]:
    """Ids of the platforms the text names, sorted.

    A platform matches when its id, name or an alias occurs in the text as a whole word.
    When a matched platform matched through a term no other loaded platform has, only
    those platforms are returned; otherwise every match is.
    """
    matched: dict[str, set[str]] = {}
    for platform_id, platform in platforms.items():
        hits = {term for term in platform.terms()
                if re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", text, re.IGNORECASE)}
        if hits:
            matched[platform_id] = hits

    def exclusive(platform_id: str) -> bool:
        others = set().union(*(platforms[other].terms() for other in platforms if other != platform_id))
        return bool(matched[platform_id] - others)

    exclusive_ids = [pid for pid in matched if exclusive(pid)]
    return sorted(exclusive_ids or matched)


def main(argv: list[str] | None = None, directory: Path = PLATFORMS_DIR) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.platforms")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    resolver = commands.add_parser("resolve")
    resolver.add_argument("text")
    guide = commands.add_parser("guidance")
    guide.add_argument("id")
    args = parser.parse_args(argv)

    platforms = load_platforms(directory)
    if args.command == "list":
        print(json.dumps({"matches": sorted(platforms)}))
    elif args.command == "resolve":
        print(json.dumps({"matches": resolve(args.text, platforms)}))
    else:
        if args.id not in platforms:
            print(f"unknown platform: {args.id}", file=sys.stderr)
            return 1
        print(platforms[args.id].guidance, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
