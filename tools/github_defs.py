"""GitHub-side definitions kept as files: render a ruleset template and compare it with the live one.

Templates live in the models repository (config/github/rulesets/*.json). Values that differ per
organization are written as "{{name}}" and replaced from a context such as
{"da_team_id": 42, "app_id": 7}. Nothing here calls GitHub or changes it.
"""

import json
import re

_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
SERVER_FIELDS = ("id", "node_id", "created_at", "updated_at", "_links", "source", "source_type",
                 "current_user_can_bypass")


def render_ruleset(template, ctx: dict):
    """A copy of the template with every {{name}} replaced. A string that is only a placeholder
    becomes the context value as it is (so ids stay numbers). KeyError for an unknown name."""
    if isinstance(template, dict):
        return {k: render_ruleset(v, ctx) for k, v in template.items()}
    if isinstance(template, list):
        return [render_ruleset(v, ctx) for v in template]
    if isinstance(template, str):
        whole = _PLACEHOLDER.fullmatch(template)
        if whole:
            return ctx[whole.group(1)]
        return _PLACEHOLDER.sub(lambda m: str(ctx[m.group(1)]), template)
    return template


def _same(live_value, wanted_value) -> bool:
    """Equal, where a parameter GitHub leaves out counts as its empty default (False, 0, [])."""
    return live_value == wanted_value or (live_value is None and not wanted_value)


def _clean(ruleset: dict) -> dict:
    return {k: v for k, v in ruleset.items() if k not in SERVER_FIELDS}


def _checks(rule: dict) -> set:
    return {(c["context"], c.get("integration_id")) for c in rule.get("parameters", {}).get("required_status_checks", [])}


def ruleset_diff(live: dict, wanted: dict) -> list[str]:
    """What differs, in words. [] when the live ruleset matches the wanted one. GitHub fills in
    parameters the definition does not mention; only what the definition names is compared."""
    a, b = _clean(live), _clean(wanted)
    out = []
    for key in ("name", "target", "enforcement", "conditions"):
        if a.get(key) != b.get(key):
            out.append(f"{key}: live {a.get(key)!r}, wanted {b.get(key)!r}")
    key = lambda actors: sorted(json.dumps(x, sort_keys=True) for x in actors)
    if key(a.get("bypass_actors", [])) != key(b.get("bypass_actors", [])):
        out.append(f"bypass actors differ: live {a.get('bypass_actors', [])}, wanted {b.get('bypass_actors', [])}")
    live_rules = {r["type"]: r for r in a.get("rules", [])}
    want_rules = {r["type"]: r for r in b.get("rules", [])}
    for kind in sorted(set(want_rules) - set(live_rules)):
        out.append(f"rule {kind} is missing")
    for kind in sorted(set(live_rules) - set(want_rules)):
        out.append(f"rule {kind} is not wanted")
    for kind in sorted(set(live_rules) & set(want_rules)):
        if kind == "required_status_checks":
            have, want = _checks(live_rules[kind]), _checks(want_rules[kind])
            for context, _ in sorted(want - have):
                out.append(f"required check {context} is missing or has another app")
            for context, _ in sorted(have - want):
                out.append(f"required check {context} is not wanted")
            pa = live_rules[kind].get("parameters", {}); pb = want_rules[kind].get("parameters", {})
            for k in sorted(pb):
                if k != "required_status_checks" and not _same(pa.get(k), pb.get(k)):
                    out.append(f"{kind}.{k}: live {pa.get(k)!r}, wanted {pb.get(k)!r}")
        else:
            pa = live_rules[kind].get("parameters", {}); pb = want_rules[kind].get("parameters", {})
            for k in sorted(pb):
                if not _same(pa.get(k), pb.get(k)):
                    out.append(f"{kind}.{k}: live {pa.get(k)!r}, wanted {pb.get(k)!r}")
    return out


def team_commands(org: str, team: str, members: list[str]) -> list[str]:
    """The gh commands that create the team and add its members, for a person to run."""
    cmds = [f"gh api -X POST orgs/{org}/teams -f name={team} -f privacy=closed"]
    cmds += [f"gh api -X PUT orgs/{org}/teams/{team}/memberships/{login} -f role=member" for login in members]
    return cmds
