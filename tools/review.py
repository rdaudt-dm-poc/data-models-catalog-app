"""The AI review around the model call: what goes in, and what is published.

Usage:
  python -m tools.review prepare BASE_SHA HEAD_SHA --body FILE --out DIR
  python -m tools.review extract STREAM_FILE --out FILE
  python -m tools.review finish BASE_SHA HEAD_SHA [--raw FILE] [--previous FILE] [--body FILE] --out DIR

The model has no tools: everything it reads is in the prompt, and every line
that comes from the pull request is numbered so it cannot pass as instructions.
Its output is only data. Severity and the verdict are decided here, from the
rule catalog in the checkout (main in CI).
"""

import argparse
import contextlib
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

from tools import catalog as data_catalog
from tools import areas, paths, privacy, similar
from tools.check_parse import load_change
from tools.classification import CATEGORIES, LEVELS, classify_name, load_patterns
from tools.diff_classify import classify
from tools.impact import LINEAGE, assess, render
from tools.layout import load_models, model_dir, platform_of
from tools.lineage import FileLineage
from tools.platforms import load_platforms
from tools.standards import STANDARDS, _line, applicable, change_findings, new_findings
from tools.textsafe import safe as _safe
from tools.validate import model_errors

SKILL = Path(__file__).parent.parent / "authoring" / "skills" / "model-review" / "SKILL.md"
MARKER = "<!-- ai-review"
LIMIT = 200_000  # characters of changed model text sent to the model

_STRING = {"type": "string"}
DUPLICATE_RULE = "M-01"
RELATIONSHIPS = ["same concept", "subtype or role", "same concept in another layer", "related", "unrelated"]
RECOMMENDATIONS = ["reuse", "extend", "create new"]
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["findings", "observations", "similar", "privacy"],
    "properties": {
        "findings": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["rule", "file", "line", "message", "suggestion"],
            "properties": {"rule": _STRING, "file": _STRING, "line": {"type": "integer"},
                           "message": _STRING, "suggestion": _STRING}}},
        "observations": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["message"], "properties": {"message": _STRING}}},
        "similar": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["table", "candidate", "relationship", "recommendation", "evidence"],
            "properties": {"table": _STRING, "candidate": _STRING,
                           "relationship": {"type": "string", "enum": RELATIONSHIPS},
                           "recommendation": {"type": "string", "enum": RECOMMENDATIONS},
                           "evidence": _STRING}}},
        "privacy": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["column", "category", "level", "clause", "reason"],
            "properties": {"column": _STRING,
                           "category": {"type": "string", "enum": [*CATEGORIES, "none"]},
                           "level": {"type": "string", "enum": list(LEVELS)},
                           "clause": _STRING, "reason": _STRING}}},
    },
}
MAX_NEW_COLUMNS = 100  # the model answers for each one: output tokens are bounded
POLICY = STANDARDS / "data-classification-policy.md"


class ReviewError(Exception):
    """There is no verdict. The check fails."""


def _numbered(text: str) -> str:
    return "\n".join(f"{n}| {line}" for n, line in enumerate(text.splitlines(), 1)) or "(empty)"


def build_prompt(rules: str, exceptions: str, changed: dict[str, tuple[str, str]], changes: str,
                 impact: str, validator: str, body: str, platform_guidance: str = "",
                 similar_tables: str = "", extra_sections: list | None = None) -> str:
    """changed maps path to (text before, text after)."""
    sections = [("RULE CATALOG", rules), ("STANDING EXCEPTIONS", exceptions or "(none)"),
                ("PLATFORM GUIDANCE", platform_guidance or "(none)")]
    sections += [
        ("PULL REQUEST DESCRIPTION", _numbered(body)),
        ("DIFF CLASSIFICATION", _numbered(changes)),
        ("IMPACT REPORT", _numbered(impact)),
        ("VALIDATOR FINDINGS", _numbered(validator)),
    ]
    for path, (before, after) in sorted(changed.items()):
        name = json.dumps(path)
        sections.append((f"FILE {name} BEFORE", _numbered(before)))
        sections.append((f"FILE {name} AFTER", _numbered(after)))
    if similar_tables:
        sections.append(("SIMILAR TABLES", _numbered(similar_tables)))
    sections += extra_sections or []
    return "\n\n".join(f"=== {title} ===\n{text}" for title, text in sections) + "\n"


def system_prompt(skill: str) -> str:
    return re.sub(r"\A---\n.*?\n---\n\s*", "", skill, flags=re.S)


def read_stream(text: str) -> dict:
    """The structured output of a `claude -p --output-format stream-json` run."""
    messages = []
    for line in text.splitlines():
        try:
            messages.append(json.loads(line))
        except ValueError:
            continue
    messages = [m for m in messages if isinstance(m, dict)]
    init = next((m for m in messages if m.get("type") == "system" and m.get("subtype") == "init"), None)
    if init is None:
        raise ReviewError("the run did not start")
    extra = [t for t in init.get("tools", ["unknown"]) if t != "StructuredOutput"]
    if extra or init.get("mcp_servers"):
        raise ReviewError(f"the run had tools it must not have: {extra or init['mcp_servers']}")
    result = next((m for m in reversed(messages) if m.get("type") == "result"), {})
    if result.get("subtype") != "success" or result.get("is_error"):
        raise ReviewError(f"the run did not finish: {result.get('subtype', 'no result')}")
    if not isinstance(result.get("structured_output"), dict):
        raise ReviewError("the run returned no structured output")
    return result["structured_output"]


def _items(raw, key: str) -> list[dict]:
    items = raw.get(key) if isinstance(raw, dict) else None
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise ReviewError(f"the output has no list of {key}")
    return items


def normalize(raw, rules: list[dict], paths: set[str], rules_sha: str, validator=()) -> dict:
    """The model's output as the published contract, plus what the validator found."""
    catalog = {r["id"]: r for r in rules
               if r["enforcement"] in ("ai", "both") and "not_enforced" not in r}
    findings, observations = [], [{"message": str(o.get("message", ""))}
                                  for o in _items(raw, "observations")]
    for item in _items(raw, "findings"):
        rule = catalog.get(str(item.get("rule", "")))
        message = str(item.get("message", ""))
        if rule is None:
            label = f"{item.get('rule')}: " if item.get("rule") else ""
            observations.append({"message": label + message})
            continue
        line = item.get("line")
        findings.append({
            "id": f"F{len(findings) + 1}",
            "rule": rule["id"],
            "file": item.get("file") if item.get("file") in paths else "",
            "line": line if isinstance(line, int) and line > 0 else 1,
            "severity": rule["severity"],
            "message": message,
            "suggestion": str(item.get("suggestion", "")),
        })
    seen = {(f["rule"], f["file"]) for f in findings}
    for item in validator:
        if (item["rule"], item["file"]) not in seen:
            findings.append({"id": f"F{len(findings) + 1}", "suggestion": "", **item})
    blocked = any(f["severity"] == "blocking" for f in findings)
    return {"verdict": "not_recommended" if blocked else "recommended", "rules_sha": rules_sha,
            "findings": findings, "observations": observations}


def similar_tables(found: dict[str, list[dict]], column_descriptions: bool = True) -> str:
    """Which tables to compare with each new one, then each of those tables once."""
    found = {table: group for table, group in found.items() if group}
    lines = [f"Candidates for new table {table}: {', '.join(c['id'] for c in group)}"
             for table, group in found.items()]
    for c in {c["id"]: c for group in found.values() for c in group}.values():
        lines += ["", f"Table {c['id']} ({c['name']})", f"Description: {c['description']}"]
        for column in c["columns"]:
            note = f": {column['description']}" if column_descriptions and column["description"] else ""
            lines.append(f"  {column['name']} {column['type']}{note}")
    return "\n".join(lines)


def judgements(raw, base_models: dict, head_models: dict) -> list[dict]:
    """The model's comparisons that are about a new table and another table of its model.

    A new table that has others to be compared with and was not judged is no
    verdict: silence must not read as "no duplicates".
    """
    new = {t["id"]: t for t in similar.new_tables(base_models, head_models)}
    pool: dict[str, set[str]] = {}
    for folder, group in similar.tables(base_models).items():
        pool[folder] = {t["id"] for t in group}
    for table in new.values():
        pool.setdefault(model_dir(table["path"]), set()).add(table["id"])

    items = raw.get("similar") if isinstance(raw, dict) else None
    rows = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        table = new.get(str(item.get("table", "")))
        candidate = str(item.get("candidate", ""))
        if (table is None or candidate == table["id"] or candidate not in pool[model_dir(table["path"])]
                or item.get("relationship") not in RELATIONSHIPS):
            continue
        rows.append({"table": table["id"], "candidate": candidate, "relationship": item["relationship"],
                     "recommendation": str(item.get("recommendation", "")),
                     "evidence": str(item.get("evidence", "")),
                     "name": table["name"], "path": table["path"]})
    judged = {row["table"] for row in rows}
    missing = [i for i, t in new.items() if i not in judged and len(pool[model_dir(t["path"])]) > 1]
    if missing:
        raise ReviewError(f"the new tables {', '.join(sorted(missing))} were not compared with the others")
    return rows


def _justified_for(body: str, name: str, path: str = "") -> bool:
    """A Justification: line that is about this table: it starts with its name.

    A reason for dropping a column often mentions the table the column moves to,
    so a name anywhere in a line does not count.
    """
    text = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    stem = path.rsplit("/", 1)[-1].removesuffix(".yaml")  # Sales.Customer
    subject = "|".join(re.escape(n) for n in (stem, name) if n)
    pattern = rf"^[ \t]*(?i:justification):[ \t]*`?(?:{subject})(?![A-Za-z0-9_]|\.[A-Za-z0-9_])"
    return re.search(pattern, text, flags=re.M) is not None


def _unanswered(raw: dict, expected: dict[str, list[str]]) -> int:
    """How many comparisons that were asked for are missing from the answer."""
    items = raw.get("similar") if isinstance(raw.get("similar"), list) else []
    answered = {(str(i.get("table")), str(i.get("candidate"))) for i in items if isinstance(i, dict)}
    return sum((table, c) not in answered for table, group in expected.items() for c in group)


def duplicate_findings(rows: list[dict], head_texts: dict[str, str], body: str, rule: dict) -> list[dict]:
    """One finding per new table that repeats a concept without saying why."""
    same: dict[str, list[dict]] = {}
    for row in rows:
        if row["relationship"] == "same concept" and not _justified_for(body, row["name"], row["path"]):
            same.setdefault(row["table"], []).append(row)
    return [{
        "rule": rule["id"], "severity": rule["severity"], "file": group[0]["path"],
        "line": _line(head_texts.get(group[0]["path"], ""), table),
        "message": f"{group[0]['name']} holds the same concept as {', '.join(r['candidate'] for r in group)}. "
                   f"{group[0]['evidence']}",
        "suggestion": f"Reuse or extend the existing table, or add a line to the description starting "
                      f"Justification: {group[0]['name']}, followed by the reason.",
    } for table, group in same.items()]


def similar_section(new: list[dict], rows: list[dict], body: str) -> str:
    """What the comment says about each new table."""
    if not new:
        return ""
    lines = ["## Similar tables"]
    for table in new:
        lines.append(f"\n**{_safe(table['id'])}**")
        if not table["description"].strip():
            lines.append("\nThis table has no description. Add one so that it can be compared properly.")
        if _justified_for(body, table["name"], table.get("path", "")):
            lines.append("\nThe description justifies this table.")
        shown = [r for r in rows if r["table"] == table["id"] and r["relationship"] != "unrelated"]
        lines.append("")
        lines += [f"- {_safe(r['candidate'])}: {r['relationship']}, suggests {_safe(r['recommendation'])}. "
                  f"{_safe(r['evidence'])}" for r in shown] or ["No other table of this model was judged similar."]
    return "\n".join(lines)


def _summary(result: dict | None, reason: str, heading: str = "No verdict.") -> str:
    if result is None:
        return f"**{heading}** {reason}"
    verdict = "Recommended" if result["verdict"] == "recommended" else "Not recommended"
    lines = [f"**{verdict}.** This is advice: a data architect decides."]
    for f in result["findings"]:
        where = f" `{f['file']}` line {f['line']}" if f["file"] else ""
        lines.append(f"\n**{f['id']} · {f['rule']} · {f['severity']}**{where}\n")
        lines.append(f"{_safe(f['message'])}")
        if f["suggestion"]:
            lines.append(f"\nSuggestion: {_safe(f['suggestion'])}")
    if result["observations"]:
        lines.append("\n**Observations** (never block)\n")
        lines += [f"- {_safe(o['message'])}" for o in result["observations"][:20]]
    return "\n".join(lines)


def _data(result: dict | None, head_sha: str, runs: int, privacy: list | None = None) -> str:
    """For tools.decisions. IDs and hashes only, on the second line, where no
    text from the model or the pull request can be."""
    data = {"verdict": result["verdict"] if result else None,
            "rules_sha": result["rules_sha"] if result else None, "head": head_sha, "runs": runs,
            "findings": [{key: f[key] for key in ("id", "rule", "severity")}
                         for f in (result["findings"] if result else [])],
            "privacy": privacy or []}
    return f"<!-- ai-data {json.dumps(data)} -->"


def comment(result: dict | None, failures: int, head_sha: str, reason: str = "",
            heading: str = "No verdict.", runs: int = 0, similar_text: str = "",
            privacy_text: str = "", privacy: list | None = None, areas_text: str = "") -> str:
    foot = f"Reviewed commit {head_sha[:8]}."
    if result:
        foot += f" Rules {result['rules_sha']}."
    return (f"{MARKER} failures={failures} -->\n{_data(result, head_sha, runs, privacy)}\n## AI review\n\n"
            + (f"{privacy_text[:16000]}\n" if privacy_text else "")
            + (f"{areas_text[:8000]}\n\n" if areas_text else "")
            + f"{_summary(result, reason, heading)[:25000]}\n\n"
            + (f"{similar_text[:12000]}\n\n" if similar_text else "") + f"{foot}\n")


def failed_count(previous: str) -> int:
    found = re.match(r"<!-- ai-review failures=(\d+) -->", previous or "")
    return int(found.group(1)) if found else 0


def run_count(previous: str) -> int:
    """How many reviews have reached a verdict, from the comment being replaced."""
    found = re.match(r"<!-- ai-review failures=\d+ -->\r?\n<!-- ai-data (\{.*\}) -->", previous or "")
    return json.loads(found[1])["runs"] if found else 0


def routing(result: dict | None, previous: int) -> dict:
    passed = bool(result) and result["verdict"] == "recommended"
    return {"passed": passed, "failures": 0 if passed else previous + 1}


def _payload(conclusion: str, title: str, summary: str, head_sha: str) -> dict:
    return {"name": "ai-review", "head_sha": head_sha, "status": "completed",
            "conclusion": conclusion, "output": {"title": title, "summary": summary[:60000]}}


def check(result: dict | None, head_sha: str, texts: dict[str, str], reason: str = "",
          to_check: int = 0) -> dict:
    """The body of the ai-review check run. No verdict is a failure."""
    passed = bool(result) and result["verdict"] == "recommended"
    findings = result["findings"] if result else []
    blocking = sum(f["severity"] == "blocking" for f in findings)
    title = (f"{blocking} blocking, {len(findings) - blocking} advisory" if result else "No verdict")
    if to_check:
        title += f" · privacy: {to_check} to check"
    payload = _payload("success" if passed else "failure", title, _summary(result, reason), head_sha)
    annotations = []
    for f in [f for f in findings if f["file"] in texts][:50]:
        line = min(f["line"], len(texts[f["file"]].splitlines()) or 1)
        annotations.append({
            "path": f["file"], "start_line": line, "end_line": line,
            "annotation_level": "failure" if f["severity"] == "blocking" else "warning",
            "title": f["rule"], "message": f["message"][:600] or f["rule"]})
    payload["output"]["annotations"] = annotations
    return payload


def precheck(base: dict[str, str], head: dict[str, str]) -> str:
    """unchanged | invalid | too_large | review"""
    changed = [p for p in base.keys() | head.keys() if base.get(p) != head.get(p)]
    if not changed:
        return "unchanged"
    if model_errors(head):
        return "invalid"
    if sum(len(base.get(p, "")) + len(head.get(p, "")) for p in changed) > LIMIT:
        return "too_large"
    return "review"


_SKIPPED = {
    "unchanged": "This pull request changes no model file, so there was nothing to review.",
    "invalid": "Not reviewed: fix the model-schema check first.",
    "too_large": "The change is too large for the AI review. A data architect has to review it.",
}


def _read(name: str) -> str:
    return (STANDARDS / name).read_text(encoding="utf-8")


def _rules_sha() -> str:
    text = _read("rules.yaml") + _read("exceptions.yaml")
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _models(texts: dict[str, str]) -> dict:
    return load_models(texts)


def validator_findings(base_texts: dict[str, str], head_texts: dict[str, str], body: str):
    """What the standards check reports for this change."""
    base, head = _models(base_texts), _models(head_texts)
    rules = yaml.safe_load(_read("rules.yaml"))
    exceptions = yaml.safe_load(_read("exceptions.yaml")) or []
    found = new_findings(base, head, rules, exceptions)
    return found + change_findings(base, head, rules, exceptions,
                                   FileLineage.from_file(LINEAGE), body)


def _neighbour(entry: dict) -> str:
    return (f"{entry['schema']}.{entry['table']}.{entry['column']} "
            f"({entry['level']}{', ' + entry['category'] if entry['category'] else ''})")


def _new_column_lines(new: list[dict], patterns: dict, near: dict) -> list[str]:
    lines = []
    for t in new:
        hit = classify_name(t["schema"], t["table"], t["column"], patterns)
        match = f"{hit[0]}{', ' + hit[1] if hit[1] else ''}" if hit else "none"
        one = lambda text: " ".join(str(text).split())  # noqa: E731 - a newline would fake a numbered row
        line = (f"{one(t['id'])} | table {one(t['table'])} | column {one(t['column'])} | type {one(t['type'])} | "
                f"description: {one(t['description']) or '(none)'} | name pattern: {match}")
        if near.get(t["id"]):
            line += " | similar catalogued columns: " + "; ".join(_neighbour(e) for e in near[t["id"]])
        lines.append(line)
    return lines


def privacy_sections(base: dict, head: dict, room: int) -> list[tuple[str, str]]:
    """The policy and the new columns, when there are new columns and they fit in `room` characters.

    Neighbours from the catalog give way first. A catalog or a search that fails only
    means the model works without them: the answer is then judged on names alone.
    """
    new = [t for t in privacy.touched_columns(base, head) if t["kind"] == "new"]
    if not new:
        return []
    patterns = load_patterns()
    # The answer must cover every column listed, so the list is bounded: name matches first.
    new.sort(key=lambda t: not (classify_name(t["schema"], t["table"], t["column"], patterns) or (0, None))[1])
    new = new[:MAX_NEW_COLUMNS]
    policy = POLICY.read_text(encoding="utf-8")
    near = {}
    try:
        near = data_catalog.load(paths.models_root()).neighbours(
            [{**t, "key": t["key"]} for t in new])
    except (data_catalog.CatalogError, similar.SearchError) as error:
        print(f"No neighbours for the new columns: {error}", file=sys.stderr)
    room -= len(policy)
    for neighbours in (near, {}):
        lines = _new_column_lines(new, patterns, neighbours)
        while lines and sum(len(l) + 8 for l in lines) > room:
            lines.pop()  # columns left out are shown as not assessed
        if len(lines) == len(new):
            break
    if not lines:
        return []
    return [("DATA CLASSIFICATION POLICY", policy), ("NEW COLUMNS", _numbered("\n".join(lines)))]


def prompt_for(base_texts: dict[str, str], head_texts: dict[str, str], body: str,
               asked: dict | None = None) -> str:
    """asked, when given, is filled with the candidate ids the answer must cover."""
    base, head = _models(base_texts), _models(head_texts)
    lineage = FileLineage.from_file(LINEAGE)
    changes = classify(base, head)
    found = validator_findings(base_texts, head_texts, body)
    changed = {p: (base_texts.get(p, ""), head_texts.get(p, ""))
               for p in base_texts.keys() | head_texts.keys()
               if base_texts.get(p) != head_texts.get(p)}
    touched = sorted({p for p in map(platform_of, changed) if p})
    platforms = load_platforms()
    guidance = "\n\n".join(f"--- {t}\n{platforms[t].guidance}" for t in touched if t in platforms)
    nearby = similar.candidates(base, head)
    if asked is not None:
        asked.update({table: [c["id"] for c in group] for table, group in nearby.items()})
    size = sum(len(before) + len(after) for before, after in changed.values())
    compared = similar_tables(nearby)
    if size + len(compared) > LIMIT:
        compared = similar_tables(nearby, column_descriptions=False)
    if compared and size + len(compared) > LIMIT:
        raise similar.SearchError("the tables to compare with do not fit within the size limit")
    extra = privacy_sections(base, head, LIMIT - size - len(compared))
    rules = yaml.safe_load(_read("rules.yaml"))
    chosen = {r["id"]: r for t in touched for r in applicable(rules, t)}
    catalog = [r for r in rules if r["id"] in chosen] if touched else rules
    return build_prompt(
        yaml.safe_dump(catalog, sort_keys=False, allow_unicode=True), _read("exceptions.yaml"), changed,
        "\n".join(f"{c.kind} {c.object_id} {c.column or ''} {c.detail}".rstrip() for c in changes)
        or "(no structural change)",
        render(assess(changes, base, lineage), lineage, ""),
        "\n".join(f"{f.rule} {f.element}: {f.message}" for f in found) or "(none)",
        body, guidance, compared, extra)


def privacy_result(base: dict, head: dict, raw) -> tuple[list[dict], str, int]:
    """Flags, the comment section and how many need the data architect's eye.

    Never raises: a privacy part that breaks must not take the review with it.
    """
    try:
        touched = privacy.touched_columns(base, head)
        if not touched:
            return [], "", 0
        try:
            found = data_catalog.load(paths.models_root())
        except data_catalog.CatalogError as error:
            print(f"No catalog: {error}", file=sys.stderr)
            found = None
        flags = privacy.add_predictions(privacy.assess(touched, found, load_patterns()), raw)
        return flags, privacy.section(flags, found.exported_at if found else None), privacy.count(flags)
    except Exception as error:  # noqa: BLE001 - see the docstring
        print(f"The privacy assessment failed: {error!r}", file=sys.stderr)
        return [], "### Privacy\n\n**Not assessed.** The privacy assessment failed. See the Actions log.\n", 1


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", errors="replace", newline="\n")


def _optional(path: str | None) -> str:
    return Path(path).read_text(encoding="utf-8") if path and Path(path).is_file() else ""


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "finish"):
        command = commands.add_parser(name)
        command.add_argument("base")
        command.add_argument("head")
        command.add_argument("--out", required=True)
        command.add_argument("--body")
    commands.choices["finish"].add_argument("--raw")
    commands.choices["finish"].add_argument("--previous")
    extract = commands.add_parser("extract")
    extract.add_argument("stream")
    extract.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.command == "extract":
        try:
            raw = read_stream(_optional(args.stream))
            # Written by prepare and kept beside the stream; the publish job never sees it.
            expected = _optional(str(Path(args.stream).with_name("candidates.json")))
            if not expected:
                raise ReviewError("the list of tables to compare is missing")
            missing = _unanswered(raw, json.loads(expected))
            if missing:
                raise ReviewError(f"the answer leaves out {missing} of the tables it had to compare")
        except ReviewError as error:
            print(ascii(str(error)))
            return 1
        _write(Path(args.out), json.dumps(raw))
        return 0

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base_texts, head_texts = load_change(args.base, args.head)
    status = precheck(base_texts, head_texts)

    if args.command == "prepare":
        if status == "review":
            asked = {}
            try:
                # The workflow reads the status from stdout: nothing else may land there.
                with contextlib.redirect_stdout(sys.stderr):
                    prompt = prompt_for(base_texts, head_texts, _optional(args.body), asked)
            except similar.SearchError as error:
                print(ascii(str(error)), file=sys.stderr)
                status = "unsearched"
            else:
                _write(out / "system.txt", system_prompt(SKILL.read_text(encoding="utf-8")))
                _write(out / "prompt.txt", prompt)
                _write(out / "schema.json", json.dumps(SCHEMA))
                _write(out / "candidates.json", json.dumps(asked))
        _write(out / "status.txt", status)
        print(status)
        return 0

    previous = failed_count(_optional(args.previous))
    runs = run_count(_optional(args.previous))
    result, reason = None, _SKIPPED.get(status, "")
    body, compared = _optional(args.body), ""
    new, flags, privacy_text, to_check = [], [], "", 0
    if status in ("review", "too_large"):
        base_models, head_models = _models(base_texts), _models(head_texts)
        new = similar.new_tables(base_models, head_models)
        try:
            answer = json.loads(_optional(args.raw))
        except ValueError:
            answer = None
        flags, privacy_text, to_check = privacy_result(base_models, head_models, answer)
    if status == "too_large" and new:
        reason += " New tables were not checked for duplicates."
    if status == "review" and new and not _optional(args.raw):
        reason = ("The review did not run: the duplicate search or the model call failed, or the change "
                  "was too large for them, so new tables were not checked for duplicates. See the Actions log.")
    elif status == "review":
        try:
            text = _optional(args.raw)
            if not text:
                raise ReviewError("the model call returned nothing. See the Actions log")
            raw = json.loads(text)
            rules = yaml.safe_load(_read("rules.yaml"))
            rows = judgements(raw, base_models, head_models)
            rule = next(r for r in rules if r["id"] == DUPLICATE_RULE)
            # Code decides what is a duplicate, from the comparisons.
            if isinstance(raw, dict) and isinstance(raw.get("findings"), list):
                raw["findings"] = [f for f in raw["findings"]
                                   if not (isinstance(f, dict) and f.get("rule") == DUPLICATE_RULE)]
            validator = [{"rule": f.rule, "severity": f.severity, "message": f.message,
                          "file": f.path, "line": _line(head_texts.get(f.path, ""), f.element)}
                         for f in validator_findings(base_texts, head_texts, body)]
            validator += duplicate_findings(rows, head_texts, body, rule)
            result = normalize(raw, rules, set(base_texts) | set(head_texts), _rules_sha(), validator)
            compared = similar_section(new, rows, body)
        except (ReviewError, ValueError) as error:
            reason = f"The review did not complete: {_safe(str(error))}."

    payload = check(result, args.head, head_texts, reason, to_check)
    route = {**routing(result, previous), "privacy": to_check > 0}
    if status == "unchanged":
        # Nothing was judged: the check passes, but this is not a recommendation.
        payload = _payload("success", "No model changes", reason, args.head)
        route = {"passed": False, "failures": 0, "privacy": False}
    elif status == "invalid":
        route = {"passed": False, "failures": previous, "privacy": False}
    _write(out / "check.json", json.dumps(payload))
    heading = "Nothing to review." if status == "unchanged" else "No verdict."
    areas_text = ""
    if status != "invalid":
        try:
            areas_text = areas.section(base_texts, head_texts)
        except Exception as error:  # noqa: BLE001 - the notice must not hide the review
            print(f"The subject area notice failed: {error!r}", file=sys.stderr)
            areas_text = "## Subject areas\n\n**Not assessed.** See the Actions log."
    _write(out / "comment.md", comment(result, route["failures"], args.head, reason, heading,
                                      runs + bool(result), compared, privacy_text, privacy.record(flags),
                                      areas_text))
    _write(out / "routing.json", json.dumps(route))
    if result:
        _write(out / "result.json", json.dumps(result, indent=2))
    print(ascii(payload["output"]["title"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
