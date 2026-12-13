"""Diagram data for the ERD pull request viewer: one Model per model directory.

Works on {repo-relative path: file text} mappings and touches no disk. Objects are
matched by their stable `id`; the head side wins for content and the base side
fills what the head lacks, so removed items stay as ghosts (status "removed").
"""

from tools.diff_classify import BREAKING, classify
from tools.layout import load_manifests, load_models, model_dir

VERSION = 1


def _by_dir(texts: dict[str, str]) -> dict[str, dict[str, dict]]:
    out: dict[str, dict[str, dict]] = {}
    for path, model in load_models(texts).items():
        key = model_dir(path)
        if key is not None and isinstance(model, dict) and model.get("id"):
            out.setdefault(key, {})[model["id"]] = model
    return out


def _status(ident, base: dict, head: dict) -> str:
    if ident not in base:
        return "added"
    return "unchanged" if ident in head else "removed"


def _columns(base_obj: dict | None, head_obj: dict | None, changes: list) -> list[dict]:
    base_cols = {a["id"]: a for a in (base_obj or {}).get("attributes") or []}
    head_cols = {a["id"]: a for a in (head_obj or {}).get("attributes") or []}
    base_primary = set(((base_obj or {}).get("keys") or {}).get("primary") or [])
    head_primary = set(((head_obj or {}).get("keys") or {}).get("primary") or [])
    by_element: dict[str, list] = {}
    for c in changes:
        if c.column is not None:
            by_element.setdefault(c.element, []).append(c)
    cols = []
    for ident in [*head_cols, *(i for i in base_cols if i not in head_cols)]:
        attr = head_cols.get(ident) or base_cols[ident]
        phys = attr.get("physical") or {}
        mine = by_element.get(ident, [])
        kinds = {c.kind for c in mine}
        if ident not in base_cols:
            status = "added"
        elif ident not in head_cols:
            status = "removed"
        elif "renamed" in kinds:
            status = "renamed"
        else:
            status = "changed" if kinds else "unchanged"
        detail = "; ".join(f"was {c.column}" if c.kind == "renamed" else c.detail
                           for c in mine if c.kind == "renamed" or c.detail)
        primary = head_primary if ident in head_cols else base_primary
        cols.append({"id": ident, "name": phys.get("name", ""), "type": phys.get("type", ""),
                     "nullable": bool(phys.get("nullable")), "pk": phys.get("name") in primary,
                     "status": status, "detail": detail, "marks": [c.kind for c in mine]})
    return cols


def _edges(base_objs: dict, head_objs: dict) -> list[dict]:
    def collect(objs: dict) -> dict[str, dict]:
        found = {}
        for obj in objs.values():
            for rel in obj.get("relationships") or []:
                found[rel["id"]] = {"id": rel["id"], "from": obj["id"], "to": rel["to"],
                                    "columns": [[s, d] for s, d in (rel.get("columns") or {}).items()],
                                    "cardinality": rel.get("cardinality", ""), "kind": "relationship"}
            for target in obj.get("depends_on") or []:
                ident = f"{obj['id']}--depends_on--{target}"
                found[ident] = {"id": ident, "from": obj["id"], "to": target, "columns": [],
                                "cardinality": "", "kind": "depends_on"}
        return found

    def status(ident, base, head):
        state = _status(ident, base, head)
        if state == "unchanged" and any(base[ident][k] != head[ident][k] for k in ("to", "columns", "cardinality")):
            return "changed"
        return state

    base, head = collect(base_objs), collect(head_objs)
    return [{**(head.get(i) or base[i]), "status": status(i, base, head)} for i in [*head, *(b for b in base if b not in head)]]


def _marks(changes: list) -> list[dict]:
    return [{"kind": c.kind, "element": c.element, "detail": c.detail, "breaking": c.kind in BREAKING}
            for c in changes]


def expand(seed: set[str], edges: list[dict], depth: int) -> set[str]:
    """The seed plus `depth` hops of neighbours, following edges in both directions."""
    reached = set(seed)
    for _ in range(depth):
        step = {o for e in edges for a, b in ((e["from"], e["to"]), (e["to"], e["from"])) if a in reached for o in (b,)}
        if step <= reached:
            break
        reached |= step
    return reached


def _build_model(key: str, base_objs: dict, head_objs: dict, manifest: dict) -> dict:
    by_object: dict[str, list] = {}
    # classify wants {path: model}; only the ids matter here, so the keys are placeholders.
    for c in classify({f"b/{i}": o for i, o in base_objs.items()}, {f"h/{i}": o for i, o in head_objs.items()}):
        by_object.setdefault(c.object_id, []).append(c)
    nodes = []
    for ident in [*head_objs, *(i for i in base_objs if i not in head_objs)]:
        obj = head_objs.get(ident) or base_objs[ident]
        phys = obj.get("physical") or {}
        schema, name = phys.get("schema", ""), phys.get("name", "")
        mine = by_object.get(ident, [])
        status = _status(ident, base_objs, head_objs)
        if status == "unchanged" and mine:
            status = "renamed" if any(c.kind == "object_renamed" for c in mine) else "changed"
        nodes.append({"id": ident, "name": f"{schema}.{name}" if schema else name, "schema": schema,
                      "kind": "view" if obj.get("kind") == "view" else "table", "status": status,
                      "columns": _columns(base_objs.get(ident), head_objs.get(ident), mine),
                      "marks": _marks(mine), "impact": []})
    areas = {area: list(ids or []) for area, ids in (manifest.get("subject_areas") or {}).items()}
    area_of = {i: a for a, ids in areas.items() for i in ids}
    edges = _edges(base_objs, head_objs)  # depends_on edges carry empty columns and cardinality
    changed = [n["id"] for n in nodes if n["status"] != "unchanged" or n["marks"]]
    for e in edges:
        if e["status"] != "unchanged":
            changed += [i for i in (e["from"], e["to"]) if i not in changed]
    known = {n["id"] for n in nodes}
    index = [{"id": n["id"], "name": n["name"], "area": area_of.get(n["id"], "")} for n in nodes]
    for e in edges:  # a target in another model, or nowhere, is drawn as a stub
        if e["to"] not in known:
            known.add(e["to"])
            nodes.append({"id": e["to"], "name": e["to"], "schema": "", "kind": "stub", "status": "unchanged",
                          "columns": [], "marks": [], "impact": []})
    default = expand(set(changed), edges, 1)
    return {"key": key, "areas": areas, "nodes": nodes, "edges": edges,
            "changed": changed,
            "default": [n["id"] for n in nodes if n["id"] in default],
            "index": index,
            "scope": {"description": "", "loaded": len(index), "total": len(index)}}


def build_diagram(base_texts: dict[str, str], head_texts: dict[str, str], *,
                  lineage=None, title: str = "") -> dict:
    base, head = _by_dir(base_texts), _by_dir(head_texts)
    base_manifests, head_manifests = load_manifests(base_texts), load_manifests(head_texts)
    keys = sorted({*base, *head, *base_manifests, *head_manifests})
    models = [_build_model(k, base.get(k, {}), head.get(k, {}),
                           head_manifests.get(k) or base_manifests.get(k) or {}) for k in keys]
    return {"version": VERSION, "title": title, "notes": [], "models": models}

