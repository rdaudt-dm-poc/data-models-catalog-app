"""The file-based data catalog: what the models repository knows about each column.

`catalog/columns.json` stands in for a real catalog. Nothing else in the app knows
where column metadata comes from. Checks read it from main, never from a pull request.
"""

import json
from pathlib import Path

import numpy as np

from tools import similar
from tools.classification import CATEGORIES, LEVELS

FILE = "catalog/columns.json"
NAME_FIELDS = ("service", "database", "schema", "table", "column")
DECIDED_BY = ("override", "pattern", "default")


class CatalogError(Exception):
    """The catalog could not be read. Never the same as an empty catalog."""


def key(service: str, database: str, schema: str, table: str, column: str) -> tuple[str, ...]:
    """Five parts, never one dotted string: `Name.First` is a column name."""
    return tuple(part.casefold() for part in (service, database, schema, table, column))


def entry_key(entry: dict) -> tuple[str, ...]:
    return key(*(entry[f] for f in NAME_FIELDS))


def _text(table: str, column: str, type_: str, description: str) -> str:
    return f"{similar._words(table)} {similar._words(column)} {type_}. {description}"


def _check(entry) -> None:
    if not isinstance(entry, dict) or not all(isinstance(entry.get(f), str) for f in NAME_FIELDS):
        raise CatalogError("a column entry lacks its names")
    if entry.get("level") not in LEVELS:
        raise CatalogError(f"{entry.get('column')}: unknown level {entry.get('level')!r}")
    if entry.get("category") is not None and entry["category"] not in CATEGORIES:
        raise CatalogError(f"{entry['column']}: unknown category {entry['category']!r}")
    if entry.get("decided_by") not in DECIDED_BY:
        raise CatalogError(f"{entry['column']}: unknown decided_by {entry.get('decided_by')!r}")


class Catalog:
    def __init__(self, exported_at: str, columns: list[dict]):
        self.exported_at = exported_at
        self.columns = columns
        self._by_key = {entry_key(c): c for c in columns}
        self._vectors = None

    def lookup(self, k: tuple) -> dict | None:
        return self._by_key.get(tuple(part.casefold() for part in k))

    def neighbours(self, columns: list[dict], embed=None, limit: int = 10) -> dict[str, list[dict]]:
        """Per queried column id, the catalogued columns most like it, best first.

        A query may carry its own `key`, which is then never returned.
        """
        if not columns or not self.columns:
            return {c["id"]: [] for c in columns}
        try:
            embed = embed or similar.default_embedder()
            if self._vectors is None:
                self._vectors = np.asarray(embed([
                    _text(c["table"], c["column"], c.get("type", ""), c.get("description", ""))
                    for c in self.columns]))
            queries = np.asarray(embed([
                _text(q["table"], q["column"], q.get("type", ""), q.get("description", ""))
                for q in columns]))
            scores = queries @ self._vectors.T
        except similar.SearchError:
            raise
        except Exception as error:
            raise similar.SearchError(f"the search failed: {error}") from error
        out = {}
        for q, row in zip(columns, scores):
            own = q.get("key")
            order = [i for i in (-row).argsort(kind="stable")
                     if own is None or entry_key(self.columns[i]) != tuple(own)]
            out[q["id"]] = [self.columns[i] for i in order[:limit]]
        return out


def load(root: Path) -> Catalog:
    path = Path(root) / FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CatalogError(f"{FILE} could not be read: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("exported_at"), str) \
            or not isinstance(data.get("columns"), list):
        raise CatalogError(f"{FILE} has the wrong shape")
    for entry in data["columns"]:
        _check(entry)
    return Catalog(data["exported_at"], data["columns"])
