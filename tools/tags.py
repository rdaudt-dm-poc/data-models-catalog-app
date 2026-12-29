"""Data classification tags for columns, from the data catalog.

Read-only. The catalog (`catalog/columns.json` of the models repository) is the only
source: model files carry no classification, and nothing here writes one. A column the
catalog does not list has tag None, which means "not catalogued", never "no personal
data": the column may be new, renamed or missing from the export.
"""

from pathlib import Path

from tools.catalog import Catalog, CatalogError, key, load
from tools.classification import LEVELS


def load_optional(root: Path) -> Catalog | None:
    """The catalog, or None when there is none or it cannot be read."""
    try:
        return load(root)
    except CatalogError:
        return None


def column_tag(catalog: Catalog | None, model: dict, attribute: dict) -> dict | None:
    if catalog is None:
        return None
    physical = model.get("physical") or {}
    column = (attribute.get("physical") or {}).get("name")
    if not column or not physical.get("name"):
        return None
    entry = catalog.lookup(key(physical.get("service", ""), physical.get("database", ""),
                               physical.get("schema", ""), physical["name"], column))
    if entry is None:
        return None
    return {"level": entry["level"], "category": entry.get("category"), "by": entry["decided_by"]}


def highest(tags: list[dict | None]) -> str | None:
    """The highest level among tagged columns, or None when none is tagged."""
    levels = [t["level"] for t in tags if t]
    return max(levels, key=LEVELS.index) if levels else None


def text(tag: dict | None) -> str:
    """One line, for the assistant: 'Confidential, Contact', 'Internal', or 'not catalogued'."""
    if tag is None:
        return "not catalogued"
    return tag["level"] + (f", {tag['category']}" if tag.get("category") else "")
