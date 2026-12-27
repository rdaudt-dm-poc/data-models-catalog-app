"""Tables of a model that look like a new one: local embeddings, in memory.

Used by the AI review and, while drafting, by the modeling assistant. Nothing is
stored: every run embeds the model again. Keep callers on `candidates`, so that a
vector store can replace what is behind it.

sentence-transformers is imported only when a search actually runs, so the checks
that do not search need nothing but numpy.
"""

import re

import numpy as np

from tools.layout import model_dir

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
GENERIC = {"rowguid", "ModifiedDate"}  # columns found in most tables
LIMIT = 10


class SearchError(Exception):
    """The search did not run. Never the same as finding nothing."""


def default_embedder():
    """Texts in, one unit-length row each out. Loads the pinned model."""
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(MODEL, revision=REVISION, device="cpu")
    except Exception as error:  # not installed, download refused, corrupt cache
        raise SearchError(f"the embedding model did not load: {error}") from error
    return lambda texts: model.encode(texts, normalize_embeddings=True, show_progress_bar=False)


def tables(models: dict[str, dict]) -> dict[str, list[dict]]:
    """Model folder to its tables. Input is layout.load_models(...)."""
    found: dict[str, list[dict]] = {}
    for path, model in sorted(models.items()):
        folder = model_dir(path)
        if folder is None or model["kind"] != "table":
            continue
        found.setdefault(folder, []).append({
            "id": model["id"], "name": model["physical"]["name"],
            "description": model.get("description", ""), "path": path,
            "columns": [{"name": a["physical"]["name"], "type": a["physical"].get("type", ""),
                         "description": a.get("description", "")} for a in model["attributes"]]})
    return found


def new_tables(base: dict[str, dict], head: dict[str, dict]) -> list[dict]:
    """Tables at head whose id the base does not have, so a rename is not new."""
    known = {model["id"] for model in base.values()}
    return [t for group in tables(head).values() for t in group if t["id"] not in known]


def _words(name: str) -> str:
    """PurchaseOrderHeader -> Purchase Order Header"""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|_", " ", name)


def _text(item: dict) -> str:
    return f"{_words(item['name'])}. {item.get('description') or ''}".strip()


def _columns(table: dict) -> list[dict]:
    return [c for c in table["columns"] if c["name"] not in GENERIC]


def _ranks(scores: np.ndarray) -> np.ndarray:
    """1 = best"""
    return (-scores).argsort(kind="stable").argsort(kind="stable") + 1


def _search(proposals: list[dict], pool: list[dict], embed, limit: int) -> dict[str, list[dict]]:
    """For each proposed table, the closest of the other tables in the pool."""
    names = embed([_words(t["name"]) for t in pool])
    definitions = embed([_text(t) for t in pool])
    pairs = [(i, column) for i, t in enumerate(pool) for column in _columns(t)]
    owner = np.array([i for i, _ in pairs], dtype=int)
    columns = embed([_text(column) for _, column in pairs]) if pairs else None

    out = {}
    for proposal in proposals:
        # Best match in each table for each proposed column, averaged.
        by_column = np.zeros(len(pool))
        proposed = _columns(proposal)
        if proposed and pairs:
            similarity = columns @ embed([_text(c) for c in proposed]).T
            for i in np.unique(owner):
                by_column[i] = similarity[owner == i].max(axis=0).mean()
        signals = {"name": names @ embed([_words(proposal["name"])])[0],
                   "definition": definitions @ embed([_text(proposal)])[0],
                   "columns": by_column}
        # Reciprocal rank fusion: raw scores of different signals are not comparable.
        fused = sum(1 / (60 + _ranks(scores)) for scores in signals.values())
        order = [i for i in (-fused).argsort(kind="stable") if pool[i]["id"] != proposal["id"]]
        out[proposal["id"]] = [
            {**pool[i], "rank": rank,
             "signals": {key: round(float(scores[i]), 3) for key, scores in signals.items()}}
            for rank, i in enumerate(order[:limit], 1)]
    return out


def candidates(base: dict[str, dict], head: dict[str, dict], embed=None, limit: int = LIMIT) -> dict[str, list[dict]]:
    """New table id to the tables of its model that look most like it, best first.

    A table's model is compared as it was at base, plus the other new tables.
    """
    new = new_tables(base, head)
    if not new:
        return {}
    try:
        existing, out = tables(base), {}
        for folder in sorted({model_dir(t["path"]) for t in new}):
            here = [t for t in new if model_dir(t["path"]) == folder]
            pool = existing.get(folder, []) + here
            if len(pool) < 2:  # nothing to compare with, so nothing to load
                out.update({t["id"]: [] for t in here})
                continue
            embed = embed or default_embedder()
            out.update(_search(here, pool, embed, limit))
        return out
    except SearchError:
        raise
    except Exception as error:
        raise SearchError(f"the search failed: {error}") from error
