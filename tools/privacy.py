"""Personal and sensitive data in a change: what the catalog says, and what is predicted.

Everything here is a warning for the data architect. Nothing changes a verdict.
A missing catalog, a failed search or a missing answer is "not assessed", never
"no personal data".
"""

from tools.catalog import Catalog, key
from tools.classification import CATEGORIES, LEVELS, classify_name
from tools.textsafe import safe

CAP = 15000
HEADINGS = [
    ("catalog", "Catalog says"),
    ("catalog-old-name", "Catalog says (old name): reapply after deployment"),
    ("predicted", "Predicted"),
    ("not-assessed", "Not assessed"),
]


def _names(model: dict, attribute: dict) -> tuple[str, str, str, str, str]:
    p = model["physical"]
    return p.get("service", ""), p.get("database", ""), p.get("schema", ""), p["name"], attribute["physical"]["name"]


def _entry(kind: str, model: dict, attribute: dict, k, old_k) -> dict:
    return {"id": attribute["id"], "kind": kind, "schema": model["physical"].get("schema", ""),
            "table": model["physical"]["name"], "column": attribute["physical"]["name"],
            "type": attribute["physical"].get("type", ""), "description": attribute.get("description", ""),
            "key": k, "old_key": old_k}


def touched_columns(base: dict, head: dict) -> list[dict]:
    """Columns a change adds, alters, renames or drops. Columns match by attribute id, tables by object id."""
    before = {m["id"]: m for m in base.values() if m.get("attributes")}
    after = {m["id"]: m for m in head.values() if m.get("attributes")}
    found = []
    for table_id, model in sorted(after.items()):
        old = before.get(table_id)
        old_attributes = {a["id"]: a for a in old["attributes"]} if old else {}
        for attribute in model["attributes"]:
            k = key(*_names(model, attribute))
            previous = old_attributes.get(attribute["id"])
            if previous is None:
                found.append(_entry("new", model, attribute, k, None))
                continue
            old_k = key(*_names(old, previous))
            if old_k != k:
                names = _names(old, previous)
                found.append({**_entry("renamed", model, attribute, k, old_k),
                              "old_name": ".".join(names[2:])})
            elif previous != attribute:
                found.append(_entry("changed", model, attribute, k, old_k))
    for table_id, old in sorted(before.items()):
        kept = {a["id"] for a in after[table_id]["attributes"]} if table_id in after else set()
        for previous in old["attributes"]:
            if previous["id"] not in kept:
                found.append(_entry("dropped", old, previous, None, key(*_names(old, previous))))
    return found


def assess(touched: list[dict], catalog: Catalog | None, patterns: dict) -> list[dict]:
    flags = []
    for t in touched:
        # a renamed or dropped column is known to the catalog under its old name
        lookup = t["old_key"] if t["kind"] in ("renamed", "dropped") else t["key"]
        hit = classify_name(t["schema"], t["table"], t["column"], patterns)
        flag = {**t, "pattern": hit, "level": None, "category": None, "decided_by": None}
        if t["kind"] == "new":
            flag["source"] = "predicted-pending"
        elif catalog is None:
            flag["source"] = "not-assessed"
        else:
            entry = catalog.lookup(lookup)
            if entry is None:
                flag["source"] = "not-assessed"
            else:
                flag.update(level=entry["level"], category=entry["category"], decided_by=entry["decided_by"],
                            source="unmatched" if entry["decided_by"] == "default"
                            else "catalog-old-name" if t["kind"] == "renamed" else "catalog")
        flags.append(flag)
    return flags


def _valid(answer, flag_id: str) -> bool:
    return (isinstance(answer, dict) and answer.get("column") == flag_id
            and answer.get("category") in (*CATEGORIES, "none") and answer.get("level") in LEVELS
            and isinstance(answer.get("clause", ""), str) and isinstance(answer.get("reason", ""), str))


def add_predictions(flags: list[dict], raw) -> list[dict]:
    answers = raw.get("privacy") if isinstance(raw, dict) else None
    answers = answers if isinstance(answers, list) else []
    out = []
    for flag in flags:
        if flag["source"] != "predicted-pending":
            out.append(flag)
            continue
        answer = next((a for a in answers if _valid(a, flag["id"])), None)
        if answer is None:
            out.append({**flag, "source": "not-assessed"})
        else:
            out.append({**flag, "source": "predicted", "level": answer["level"],
                        "category": None if answer["category"] == "none" else answer["category"],
                        "clause": answer.get("clause", ""), "reason": answer.get("reason", "")})
    return out


def needs_label(flags: list[dict]) -> bool:
    # A name match is a hint; a DA's override of the column is the decision, so it does not raise the label.
    return any(f["source"] == "not-assessed" or f.get("category")
               or (f.get("decided_by") != "override" and (f.get("pattern") or (None, None))[1])
               or f.get("level") == "Restricted" for f in flags)


def count(flags: list[dict]) -> int:
    return sum(needs_label([f]) for f in flags)


def _name(f: dict, full: str | None = None) -> str:
    return "`" + safe(full or f"{f['schema']}.{f['table']}.{f['column']}").replace("`", "'") + "`"


def _line(f: dict) -> str:
    text = f"- {_name(f)} ({f['kind']})"
    if f["kind"] == "renamed" and f.get("old_name"):
        text = f"- {_name(f, f['old_name'])} → {_name(f)} (renamed)"
    if f["source"] == "not-assessed":
        text += ": not assessed"
    else:
        text += f": {f['level']}" + (f", {f['category']}" if f["category"] else "")
    if f["source"] == "predicted":
        text += (f", clause {safe(f['clause'])}" if f.get("clause") else "")
        text += f". {safe(f['reason'])}" if f.get("reason") else ""
    pattern = f.get("pattern")
    if pattern and pattern[1] and pattern[1] != f["category"]:
        text += f". The name matches a {pattern[1]} pattern"
    return text


def _group(f: dict) -> str:
    """Which heading a flag is shown under. A default-tagged column whose name now matches a pattern is not 'plain'."""
    if f["source"] == "unmatched" and (f.get("pattern") or (None, None))[1]:
        return "unmatched-named"
    return f["source"]


def section(flags: list[dict], exported_at: str | None) -> str:
    """The Privacy part of the comment, or "" when the change touches no column."""
    if not flags:
        return ""
    when = f"Catalog exported {safe(exported_at)}." if exported_at else "No catalog was available."
    head = ["### Privacy", "", f"{when} Warnings for the data architect; they never change the verdict.", ""]
    headings = [*HEADINGS[:2], ("unmatched-named", "Catalog default, but the name matches a policy pattern"),
                *HEADINGS[2:]]
    # Columns that need the data architect's eye come first, whatever their group.
    ranked = sorted(range(len(flags)), key=lambda i: not needs_label([flags[i]]))
    budget, shown = CAP - sum(map(len, head)), set()
    for i in ranked:
        f = flags[i]
        if _group(f) == "unmatched":
            continue
        line = _line(f)
        if len(line) + 1 > budget:
            continue
        budget -= len(line) + 1
        shown.add(i)
    lines = list(head)
    for group, heading in headings:
        members = [(i, flags[i]) for i in range(len(flags)) if i in shown and _group(flags[i]) == group]
        if members:
            lines += [f"**{heading}**", ""] + [_line(f) for _, f in members] + [""]
    plain = [f for f in flags if _group(f) == "unmatched"]
    listed = 0
    if plain:
        prefix = "**No pattern matched** (not reviewed by a data architect): "
        names, room = [], max(budget - len(prefix) - 4, 0)
        for f in plain:
            name = _name(f)
            if len(name) + 2 > room:
                break
            room -= len(name) + 2
            names.append(name)
        listed = len(names)
        if names:
            lines += [prefix + ", ".join(names) + (" …" if listed < len(plain) else ""), ""]
    left = len(flags) - len(shown) - listed
    if left > 0:
        lines.append(f"{left} more columns were left out to keep the comment short.")
    return "\n".join(lines).rstrip() + "\n"


def record(flags: list[dict], limit: int = 60) -> list[dict]:
    """What the decision log keeps: ids and results, the flagged ones first, capped."""
    ordered = sorted(flags, key=lambda f: not needs_label([f]))
    return [{k: f[k] for k in ("id", "source", "level", "category")} for f in ordered[:limit]]
