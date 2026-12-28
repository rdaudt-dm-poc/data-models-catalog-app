"""Remove the per-column `classification:` line from every model file.

Usage: python -m tools.strip_classification

Works in the models repository (the current directory's, or DMC_MODELS_ROOT).
Classification now lives in the data catalog. Only attribute-level lines are
removed, and every other byte of a file, line endings included, is kept.
"""

import re
import sys

from tools.layout import is_manifest
from tools.paths import models_root

_TOP_LEVEL_KEY = re.compile(r"[A-Za-z_]")  # a line that starts a new top-level key
_ATTRIBUTE_PROPERTY = re.compile(r"  classification:[ \t]*\S*[ \t]*\r?\n?\Z")


def strip(text: str) -> str:
    """Drop `classification:` lines that are properties of an attribute, nothing else."""
    out, in_attributes = [], False
    for line in text.splitlines(keepends=True):
        if _TOP_LEVEL_KEY.match(line):
            in_attributes = line.startswith("attributes:")
        elif in_attributes and _ATTRIBUTE_PROPERTY.fullmatch(line):
            continue
        out.append(line)
    return "".join(out)


def main() -> int:
    root, changed = models_root(), 0
    for path in sorted((root / "models").rglob("*.yaml")):
        if is_manifest(path.relative_to(root).as_posix()):
            continue
        raw = path.read_bytes().decode("utf-8")
        new = strip(raw)
        if new != raw:
            path.write_bytes(new.encode("utf-8"))
            changed += 1
    print(f"{changed} files changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
