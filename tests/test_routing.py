from pathlib import Path

import pytest
import yaml

from tools.diff_classify import Change
from tools.routing import MANAGED, labels, reviewers, route

FIXTURES = Path(__file__).parent / "fixtures"
MANIFEST = "models/sqlserver/AdventureWorks2019/model.yaml"
PEOPLE = {"Alice": "da", "bob": "project"}


def fixture_texts():
    return {p.relative_to(FIXTURES).as_posix(): p.read_text(encoding="utf-8")
            for p in (FIXTURES / "models").rglob("*.yaml")}


def with_new_subject_area(texts):
    manifest = yaml.safe_load(texts[MANIFEST])
    manifest["subject_areas"]["Cards"] = ["sqlserver.aw2019.sales.credit_card"]
    return {**texts, MANIFEST: yaml.safe_dump(manifest, sort_keys=False)}


def change(kind):
    return Change(kind, "e", "o", "AW.S.Order", "models/x.yaml")


@pytest.mark.parametrize("author, expected", [
    ("bob", "origin:project"), ("alice", "origin:da"), ("stranger", None),
])
def test_origin_comes_from_the_people_file_ignoring_case(author, expected):
    add, _ = labels(author, PEOPLE, [], changed=False)
    assert add == ([expected] if expected else [])


@pytest.mark.parametrize("kinds, expected", [
    (["dropped"], ["change:breaking"]),
    (["added"], ["change:additive"]),
    (["object_added", "type_narrowed"], ["change:breaking", "change:additive"]),
    (["type_widened"], ["change:other"]),
    ([], ["change:other"]),  # a description or classification edit
])
def test_change_classes_follow_the_diff(kinds, expected):
    add, _ = labels("stranger", PEOPLE, [change(k) for k in kinds], changed=True)
    assert add == expected


def test_labels_that_no_longer_apply_are_removed():
    add, remove = labels("bob", PEOPLE, [change("added")], changed=True)
    assert set(add) | set(remove) == set(MANAGED)
    assert not set(add) & set(remove)


def test_a_change_without_model_files_has_no_change_class():
    add, remove = labels("bob", PEOPLE, [], changed=False)
    assert add == ["origin:project"]
    assert "change:breaking" in remove


# GitHub refuses a review request to the author.
@pytest.mark.parametrize("author, expected", [("bob", ["Alice"]), ("ALICE", [])])
def test_reviewers_are_the_data_architects_other_than_the_author(author, expected):
    assert reviewers(author, PEOPLE) == expected


def test_a_change_to_subject_areas_only_is_change_other():
    base = fixture_texts()
    result = route("stranger", PEOPLE, base, with_new_subject_area(base))
    assert [label for label in result["add"] if label.startswith("change:")] == ["change:other"]
