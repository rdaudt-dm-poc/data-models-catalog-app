"""Diagram data for the ERD pull request viewer: one Model per model directory.

Works on {repo-relative path: file text} mappings and touches no disk. Objects are
matched by their stable `id`; the head side wins for content and the base side
fills what the head lacks, so removed items stay as ghosts (status "removed").
"""

import copy

from tools.diff_classify import BREAKING, classify
from tools.impact import assess
from tools.erd_scope import Scope, ScopeEmpty, check_depth, check_size, describe, expand, matches_model, resolve
from tools.layout import load_manifests, load_models, model_dir
from tools.tags import column_tag, highest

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


def _columns(base_obj: dict | None, head_obj: dict | None, changes: list, catalog=None) -> list[dict]:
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
                     "status": status, "detail": detail, "marks": [c.kind for c in mine],
                     "tag": column_tag(catalog, head_obj if ident in head_cols else base_obj, attr)})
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


def _build_model(key: str, base_objs: dict, head_objs: dict, manifest: dict, catalog=None) -> dict:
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
        columns = _columns(base_objs.get(ident), head_objs.get(ident), mine, catalog)
        nodes.append({"id": ident, "name": f"{schema}.{name}" if schema else name, "schema": schema,
                      "kind": "view" if obj.get("kind") == "view" else "table", "status": status,
                      "columns": columns, "level": highest([c["tag"] for c in columns]),
                      "marks": _marks(mine), "impact": []})
    areas = {area: list(ids or []) for area, ids in (manifest.get("subject_areas") or {}).items()}
    area_of = {i: a for a, ids in areas.items() for i in ids}
    edges = _edges(base_objs, head_objs)  # depends_on edges carry empty columns and cardinality
    changed = [n["id"] for n in nodes if n["status"] != "unchanged" or n["marks"]]
    for e in edges:
        if e["status"] != "unchanged":
            changed += [i for i in (e["from"], e["to"]) if i not in changed]
    changed = [i for i in changed if i in {n["id"] for n in nodes}]  # a stub is not a real object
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


def _prune(model: dict, loaded: set[str], scope: Scope) -> dict:
    """Keep the loaded nodes, the edges touching them, and a stub for each outside end."""
    by_id = {n["id"]: n for n in model["nodes"]}
    edges = [e for e in model["edges"] if e["from"] in loaded or e["to"] in loaded]
    outside = {i for e in edges for i in (e["from"], e["to"]) if i not in loaded}
    stubs = []
    for n in model["nodes"]:
        if n["id"] in outside:
            stubs.append(n if n["kind"] == "stub" else
                         {**n, "kind": "stub", "status": "unchanged", "columns": [], "marks": [], "impact": []})
    nodes = [n for n in model["nodes"] if n["id"] in loaded] + stubs
    drawn = {n["id"] for n in nodes}
    return {**model, "nodes": nodes, "edges": edges,
            "changed": [i for i in model["changed"] if i in loaded],
            "default": [i for i in model["default"] if i in drawn],
            "scope": {"description": describe(scope), "loaded": len(loaded), "total": len(model["index"])}}


def _attach_impact(models: list[dict], base_texts: dict[str, str], head_texts: dict[str, str], lineage) -> None:
    """One assess call for every change; hits that are used land on the changed node, once per name."""
    base = load_models(base_texts)
    impacts = assess(classify(base, load_models(head_texts)), base, lineage)
    hits: dict[str, dict[str, dict]] = {}
    breaking: dict[str, set] = {}
    for imp in impacts:
        found = hits.setdefault(imp.change.object_id, {})
        for h in imp.hits:
            if h.uses and h.name not in found:
                found[h.name] = {"name": h.name, "kind": h.kind, "uses": True}
        if imp.rating == "breaking":
            breaking.setdefault(imp.change.object_id, set()).add((imp.change.kind, imp.change.element, imp.change.detail))
    for model in models:
        for n in model["nodes"]:
            if n["kind"] == "stub":
                continue
            n["impact"] = list(hits.get(n["id"], {}).values())
            for m in n["marks"]:
                if (m["kind"], m["element"], m["detail"]) in breaking.get(n["id"], ()):
                    m["breaking"] = True


def build_diagram(base_texts: dict[str, str], head_texts: dict[str, str], *,
                  lineage=None, title: str = "", scope: Scope | None = None, catalog=None) -> dict:
    """With no scope, the PR's own change (changed + 1 hop) is loaded; only the hard cap applies."""
    pr_mode = scope is None
    scope = scope or Scope(changed=True, depth=1)
    check_depth(scope)
    base, head = _by_dir(base_texts), _by_dir(head_texts)
    base_manifests, head_manifests = load_manifests(base_texts), load_manifests(head_texts)
    keys = [k for k in sorted({*base, *head, *base_manifests, *head_manifests}) if matches_model(k, scope.model)]
    if scope.model and not keys:
        raise ScopeEmpty(f"no model matches {scope.model}")
    models = [_build_model(k, base.get(k, {}), head.get(k, {}),
                           head_manifests.get(k) or base_manifests.get(k) or {}, catalog) for k in keys]
    notes = []
    if lineage is None:
        notes.append("Impact omitted: lineage is not available.")
    else:  # before pruning, so only nodes that stay loaded keep their hits
        _attach_impact(models, base_texts, head_texts, lineage)
    picked = [resolve(m, scope) for m in models]
    # A pattern or area may match in only some of the models; it is an error only if it matches in none.
    missed = set.intersection(*(m for _, m in picked)) if picked else set()
    if missed:
        error = ScopeEmpty("nothing matches " + ", ".join(sorted(missed)))
        error.missed = sorted(missed)  # for a caller that can tell why they matched nothing
        raise error
    check_size(sum(len(ids) for ids, _ in picked), scope, ask=not pr_mode)
    kept = [_prune(m, ids, scope) for m, (ids, _) in zip(models, picked) if ids]
    # exported_at lets the page say how old the classification is; None means there is no catalog.
    return {"version": VERSION, "title": title, "notes": notes, "models": kept,
            "catalog": {"exported_at": catalog.exported_at} if catalog is not None else None}


def merge_since(diagram: dict, since_diagram: dict) -> dict:
    """Mark what changed since a session. Both are build_diagram results; neither is mutated."""
    since_models = {m["key"]: m for m in since_diagram["models"]}
    models = []
    for model in diagram["models"]:
        model = copy.deepcopy(model)
        models.append(model)
        theirs = since_models.get(model["key"])
        if theirs is None:
            model["since"] = {"nodes": [], "count": 0}
            continue
        since_nodes = {n["id"]: n for n in theirs["nodes"] if n["kind"] != "stub"}
        since_edges = {e["id"]: e for e in theirs["edges"]}
        marked, count = [], 0
        for n in model["nodes"]:
            old = since_nodes.get(n["id"])
            if n["kind"] == "stub" or old is None:
                continue
            if old["status"] != "unchanged":
                n["since"] = old["status"]
                marked.append(n["id"])
                count += 1
            old_cols = {c["id"]: c for c in old["columns"]}
            have = {c["id"] for c in n["columns"]}
            for c in n["columns"]:
                state = (old_cols.get(c["id"]) or {}).get("status", "unchanged")
                if state != "unchanged":
                    c["since"] = state
                    count += 1
            for ident, c in old_cols.items():
                if ident not in have and c["status"] == "removed":
                    n["columns"].append({**copy.deepcopy(c), "status": "removed", "since": "removed"})
                    count += 1
        for e in model["edges"]:
            old = since_edges.get(e["id"])
            if old is not None and old["status"] != "unchanged":
                e["since"] = old["status"]
                count += 1
        present = {n["id"] for n in model["nodes"]}
        for ident, old in since_nodes.items():
            if ident not in present and old["status"] == "removed":
                ghost = copy.deepcopy(old)
                ghost.update(status="removed", since="removed", marks=[], impact=[])
                ghost["columns"] = [{**c, "status": "removed"} for c in ghost["columns"]]
                model["nodes"].append(ghost)
                marked.append(ident)
                count += 1
        model["since"] = {"nodes": marked, "count": count}
    return {**diagram, "models": models}
