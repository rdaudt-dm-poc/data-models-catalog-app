"""What a change does to subject areas, for the data architect.

Areas are lists of object ids in a model's model.yaml. A change may leave new
tables out of every area (allowed) or place them in areas the data architect
does not agree with. Either way the review says so, every time.
"""

from tools.impact import _safe
from tools.layout import load_manifests, load_models, model_dir


def _objects(texts: dict[str, str]) -> dict[str, str]:
    """object id -> model folder"""
    return {m["id"]: model_dir(path) for path, m in load_models(texts).items()}


def _areas(texts: dict[str, str]) -> dict[str, dict[str, list[str]]]:
    """model folder -> {area: [ids]}"""
    return {folder: {str(a): list(ids or []) for a, ids in (m.get("subject_areas") or {}).items()}
            for folder, m in load_manifests(texts).items()}


def _by_object(areas: dict[str, list[str]]) -> dict[str, set[str]]:
    placed: dict[str, set[str]] = {}
    for area, ids in areas.items():
        for identifier in ids:
            placed.setdefault(identifier, set()).add(area)
    return placed


def _names(names) -> str:
    return ", ".join(_safe(n) for n in sorted(names)) or "no area"


def section(base_texts: dict[str, str], head_texts: dict[str, str]) -> str:
    """Markdown. Never empty: it says when there is nothing to report."""
    base_objects, head_objects = _objects(base_texts), _objects(head_texts)
    base_areas, head_areas = _areas(base_texts), _areas(head_texts)
    new = {i: f for i, f in head_objects.items() if i not in base_objects}

    unassigned, proposed, moved, created = [], [], [], []
    for folder in sorted(set(head_areas) | {f for f in head_objects.values()}):
        before, after = base_areas.get(folder, {}), head_areas.get(folder, {})
        placed_before, placed_after = _by_object(before), _by_object(after)
        for area in sorted(set(after) - set(before)):
            created.append(f"- {_safe(area)} in {_safe(folder)}: "
                           f"{len(after[area])} object(s), a new area")
        for identifier in sorted(i for i, f in head_objects.items() if f == folder):
            if identifier in new:
                if identifier in placed_after:
                    proposed.append(f"- {_safe(identifier)}: {_names(placed_after[identifier])}")
                else:
                    unassigned.append(f"- {_safe(identifier)}")
            elif placed_before.get(identifier, set()) != placed_after.get(identifier, set()):
                moved.append(f"- {_safe(identifier)}: {_names(placed_before.get(identifier, set()))}"
                             f" -> {_names(placed_after.get(identifier, set()))}")
        for area in sorted(set(before) - set(after)):
            moved.append(f"- area {_safe(area)} in {_safe(folder)} was removed")

    lines = ["## Subject areas", ""]
    if not (new or created or moved):
        return "\n".join(lines + ["No new tables and no change to subject areas."])
    if unassigned:
        lines += ["**Warning: not assigned to any subject area.** The change allows this; "
                  "a data architect decides whether to assign them.", ""] + unassigned + [""]
    if proposed:
        lines += ["**Assignment proposed by the author** (for the data architect to confirm "
                  "or correct):", ""] + proposed + [""]
    if created:
        lines += ["**New subject areas proposed:**", ""] + created + [""]
    if moved:
        lines += ["**Changes to existing assignments:**", ""] + moved + [""]
    return "\n".join(lines).rstrip()
