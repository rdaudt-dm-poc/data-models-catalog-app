"""Tables of a model that look like a new one: local embeddings, in memory.

Used by the AI review and, while drafting, by the modeling assistant. Nothing is
stored: every run embeds the model again.

Usage, on the working tree:
  python -m tools.similar --model models/<platform>/<Model> --name NAME [--description TEXT] [--columns A,B] Keep callers on `candidates`, so that a
vector store can replace what is behind it.

sentence-transformers is imported only when a search actually runs, so the checks
that do not search need nothing but numpy.
"""

import argparse
import re
import sys

import numpy as np

from tools.layout import load_models, model_dir
from tools.paths import models_root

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
    """1 = best. Ties share a rank, so a signal that says nothing does not order anything."""
    return (scores[None, :] > scores[:, None]).sum(axis=1) + 1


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tables of a model that look like one you are about to add.")
    parser.add_argument("--model", required=True, help="models/<platform>/<Model>")
    parser.add_argument("--name", required=True)
    parser.add_argument("--description", default="")
    parser.add_argument("--columns", default="", help="comma separated")
    args = parser.parse_args(argv)

    folder, root = args.model.replace("\\", "/").rstrip("/"), models_root()
    try:
        base = load_models({path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
                            for path in sorted((root / folder).glob("*.yaml"))})
        if not tables(base).get(folder):
            raise SearchError(f"{folder} has no tables")
        proposed = {"id": "new.table", "kind": "table", "description": args.description,
                    "physical": {"name": args.name},
                    "attributes": [{"physical": {"name": c.strip()}} for c in args.columns.split(",") if c.strip()]}
        found = candidates(base, {**base, f"{folder}/new.yaml": proposed})["new.table"]
    except Exception as error:  # an unreadable model file is also a search that did not run
        print(f"The search did not run: {error}".encode("ascii", "replace").decode())
        return 1
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for table in found:
        print(f"{table['rank']}. {table['id']} ({table['name']}): {table['description']}")
        print(f"   columns: {', '.join(c['name'] for c in table['columns'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
