"""Diagram data for the ERD pull request viewer: one Model per model directory.

Works on {repo-relative path: file text} mappings and touches no disk. Objects are
matched by their stable `id`; the head side wins for content and the base side
fills what the head lacks, so removed items stay as ghosts (status "removed").
"""

from tools.layout import load_manifests, load_models, model_dir

VERSION = 1


def _by_dir(texts: dict[str, str]) -> dict[str, dict[str, dict]]:
    out: dict[str, dict[str, dict]] = {}
    for path, model in load_models(texts).items():
        if isinstance(model, dict) and model.get("id"):
            out.setdefault(model_dir(path), {})[model["id"]] = model
    return out


def _status(ident, base: dict, head: dict) -> str:
    if ident not in base:
        return "added"
    return "unchanged" if ident in head else "removed"


def _columns(base_obj: dict | None, head_obj: dict | None) -> list[dict]:
    base_cols = {a["id"]: a for a in (base_obj or {}).get("attributes") or []}
    head_cols = {a["id"]: a for a in (head_obj or {}).get("attributes") or []}
    primary = set(((head_obj or base_obj or {}).get("keys") or {}).get("primary") or [])
    cols = []
    for ident in [*head_cols, *(i for i in base_cols if i not in head_cols)]:
        attr = head_cols.get(ident) or base_cols[ident]
        phys = attr.get("physical") or {}
        status = "added" if ident not in base_cols else "unchanged" if ident in head_cols else "removed"
        if base_obj is None:
            status = "added"
        elif head_obj is None:
            status = "removed"
        cols.append({"id": ident, "name": phys.get("name", ""), "type": phys.get("type", ""),
                     "nullable": bool(phys.get("nullable")), "pk": phys.get("name") in primary,
                     "status": status, "detail": "", "marks": []})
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

    base, head = collect(base_objs), collect(head_objs)
    return [{**(head.get(i) or base[i]), "status": _status(i, base, head)} for i in [*head, *(b for b in base if b not in head)]]


def _build_model(key: str, base_objs: dict, head_objs: dict, manifest: dict) -> dict:
    nodes = []
    for ident in [*head_objs, *(i for i in base_objs if i not in head_objs)]:
        obj = head_objs.get(ident) or base_objs[ident]
        phys = obj.get("physical") or {}
        schema, name = phys.get("schema", ""), phys.get("name", "")
        nodes.append({"id": ident, "name": f"{schema}.{name}" if schema else name, "schema": schema,
                      "kind": "view" if obj.get("kind") == "view" else "table",
                      "status": _status(ident, base_objs, head_objs),
                      "columns": _columns(base_objs.get(ident), head_objs.get(ident)),
                      "marks": [], "impact": []})
    areas = {area: list(ids or []) for area, ids in (manifest.get("subject_areas") or {}).items()}
    area_of = {i: a for a, ids in areas.items() for i in ids}
    return {"key": key, "areas": areas, "nodes": nodes, "edges": _edges(base_objs, head_objs),
            "changed": [], "default": [],
            "index": [{"id": n["id"], "name": n["name"], "area": area_of.get(n["id"], "")} for n in nodes],
            "scope": {"description": "", "loaded": len(nodes), "total": len(nodes)}}


def build_diagram(base_texts: dict[str, str], head_texts: dict[str, str], *,
                  lineage=None, title: str = "") -> dict:
    base, head = _by_dir(base_texts), _by_dir(head_texts)
    base_manifests, head_manifests = load_manifests(base_texts), load_manifests(head_texts)
    keys = sorted({*base, *head, *base_manifests, *head_manifests})
    models = [_build_model(k, base.get(k, {}), head.get(k, {}),
                           head_manifests.get(k) or base_manifests.get(k) or {}) for k in keys]
    return {"version": VERSION, "title": title, "notes": [], "models": models}
