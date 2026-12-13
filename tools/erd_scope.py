"""Which objects of a model the ERD page loads, and the limits on how many.

`select` works on one unpruned Model dict from `tools.erd_data` (every object, plus
stubs for missing targets) and returns the ids to load. Counts are loaded tables;
stubs are never counted.
"""

from dataclasses import dataclass
from fnmatch import fnmatchcase

WARN_AT = 150      # above this, refuse unless allow_large
HARD_CAP = 1500    # above this, always refuse
DETAIL_BELOW = 100  # loaded tables above this draw name-only boxes (used by the renderer)
MAX_DEPTH = 3
MAX_PAGE_BYTES = 20 * 1024 * 1024  # a built page above this is never written


@dataclass(frozen=True)
class Scope:
    model: str | None = None
    tables: tuple[str, ...] = ()
    areas: tuple[str, ...] = ()
    whole_model: bool = False
    changed: bool = False
    depth: int = 1
    allow_large: bool = False


class ScopeError(Exception):
    pass


class ScopeNeedsConfirmation(ScopeError):
    pass


class ScopeTooLarge(ScopeError):
    pass


class ScopeEmpty(ScopeError):
    pass


class PageTooLarge(ScopeError):
    pass


def check_depth(scope: Scope) -> None:
    if not 0 <= scope.depth <= MAX_DEPTH:
        raise ScopeError(f"depth must be between 0 and {MAX_DEPTH}, not {scope.depth}")


def check_size(count: int, scope: Scope, *, ask: bool = True) -> None:
    """Refuse a load of `count` tables. `ask=False` skips the confirmation (PR mode)."""
    if count > HARD_CAP:
        raise ScopeTooLarge(f"{count} tables would load, above the limit of {HARD_CAP}; "
                            "choose a subject area or a table pattern")
    if ask and count > WARN_AT and not scope.allow_large:
        raise ScopeNeedsConfirmation(f"{count} tables would load, above {WARN_AT}; add --allow-large, "
                                     "or choose a subject area or a table pattern")


def check_page(page: str) -> None:
    """Refuse a built page above MAX_PAGE_BYTES: the table count alone does not bound its size."""
    size = len(page.encode("utf-8"))
    if size > MAX_PAGE_BYTES:
        raise PageTooLarge(f"the page would be {size / 1048576:.1f} MB (limit {MAX_PAGE_BYTES // 1048576} MB); "
                           "choose a narrower scope (subject area, table pattern or lower depth)")


def expand(seed: set[str], edges: list[dict], depth: int) -> set[str]:
    """The seed plus `depth` hops of neighbours, following edges in both directions."""
    reached = set(seed)
    for _ in range(depth):
        step = set()
        for e in edges:
            if e["from"] in reached:
                step.add(e["to"])
            if e["to"] in reached:
                step.add(e["from"])
        if step <= reached:
            break
        reached |= step
    return reached


def is_whole(scope: Scope) -> bool:
    return scope.whole_model or not (scope.tables or scope.areas or scope.changed)


def matches_model(key: str, wanted: str | None) -> bool:
    if not wanted:
        return True
    want = wanted.replace("\\", "/").strip("/")
    return key == want or key.endswith("/" + want)


def describe(scope: Scope) -> str:
    if is_whole(scope):
        return "whole model"
    parts = []
    if scope.changed:
        parts.append("changed")
    if scope.tables:
        parts.append("tables " + ", ".join(scope.tables))
    if scope.areas:
        parts.append("area " + ", ".join(scope.areas))
    if scope.depth:
        parts.append(f"{scope.depth} hop" + ("s" if scope.depth != 1 else ""))
    return " + ".join(parts)


def resolve(model: dict, scope: Scope) -> tuple[set[str], set[str]]:
    """The ids to load for one model, and the selectors (patterns, areas) that matched nothing."""
    check_depth(scope)
    real = {n["id"]: n for n in model["nodes"] if n["kind"] != "stub"}
    if is_whole(scope):
        return set(real), set()
    seed = {i for i in model["changed"] if i in real} if scope.changed else set()
    missed = set()
    for pattern in scope.tables:
        hits = {i for i, n in real.items() if fnmatchcase(n["name"].lower(), pattern.lower())}
        seed |= hits
        if not hits:
            missed.add(pattern)
    for area in scope.areas:
        hits = {i for i in model["areas"].get(area, ()) if i in real}
        seed |= hits
        if not hits:
            missed.add(area)
    return expand(seed, model["edges"], scope.depth) & set(real), missed


def select(model: dict, scope: Scope) -> set[str]:
    ids, missed = resolve(model, scope)
    if missed:
        raise ScopeEmpty("nothing matches " + ", ".join(sorted(missed)))
    return ids
