import copy

import pytest

from tools.catalog import Catalog
from tools.classification import load_patterns
from tools.privacy import (add_predictions, assess, needs_label, record, section, touched_columns)

PATTERNS = load_patterns()
NEW_ID = "t.person.home_phone"


def attribute(name, id=None, **more):
    return {"id": id or f"t.person.{name.lower()}", "description": "", "logical": {"name": name},
            "physical": {"name": name, "type": "nvarchar(25)", "nullable": True},
            **more}


def table(columns, name="Person", schema="Person"):
    return {"id": "t.person", "kind": "table", "description": "",
            "physical": {"service": "local-sqlserver", "database": "AdventureWorks2019",
                         "schema": schema, "name": name},
            "attributes": columns}


BASE = {"models/p/m/Person.yaml": table([attribute("LastName"), attribute("Title")])}


def head(**kw):
    return {"models/p/m/Person.yaml": table(**kw)}


def entry(column, level="Confidential", category="Identity", decided_by="pattern", table="Person"):
    return {"service": "local-sqlserver", "database": "AdventureWorks2019", "schema": "Person",
            "table": table, "column": column, "type": "x", "nullable": True, "description": "",
            "level": level, "category": category, "decided_by": decided_by}


CATALOG = Catalog("2026-12-28", [entry("LastName"), entry("Title", "Internal", None, "default")])


def with_column(name):
    return head(columns=[attribute("LastName"), attribute("Title"), attribute(name, id=NEW_ID)])


def renamed(models):
    m = copy.deepcopy(models)
    m["models/p/m/Person.yaml"]["attributes"][0]["physical"]["name"] = "Surname"
    return m


def test_renamed_column_and_table_use_the_old_name():
    [flag] = assess(touched_columns(BASE, renamed(BASE)), CATALOG, PATTERNS)
    assert flag["kind"] == "renamed" and flag["source"] == "catalog-old-name"
    assert flag["category"] == "Identity"
    moved = copy.deepcopy(BASE)
    moved["models/p/m/Person.yaml"]["physical"]["name"] = "Human"
    flags = assess(touched_columns(BASE, moved), CATALOG, PATTERNS)
    assert {f["kind"] for f in flags} == {"renamed"}
    assert next(f for f in flags if f["column"] == "LastName")["source"] == "catalog-old-name"


def test_new_column_waits_for_a_prediction_and_keeps_its_name_match():
    [flag] = assess(touched_columns(BASE, with_column("HomePhone")), CATALOG, PATTERNS)
    assert (flag["source"], flag["pattern"]) == ("predicted-pending", ("Confidential", "Contact"))


def answer(**more):
    return {"column": NEW_ID, "category": "Contact", "level": "Confidential", "clause": "3.2",
            "reason": "a phone number", **more}


@pytest.mark.parametrize("raw", [None, {}, {"privacy": "x"}, {"privacy": [{"column": "other"}]},
                                 {"privacy": [answer(category="Nope")]},
                                 {"privacy": [answer(level="Secret")]}])
def test_missing_or_bad_prediction_is_not_assessed(raw):
    flags = assess(touched_columns(BASE, with_column("HomePhone")), CATALOG, PATTERNS)
    [flag] = add_predictions(flags, raw)
    assert flag["source"] == "not-assessed" and needs_label([flag])


def test_valid_prediction_and_none_category():
    flags = assess(touched_columns(BASE, with_column("Foo")), CATALOG, PATTERNS)
    [flag] = add_predictions(flags, {"privacy": [answer(category="none", level="Internal")]})
    assert (flag["source"], flag["category"], flag["level"]) == ("predicted", None, "Internal")
    assert not needs_label([flag])


def test_no_catalog_means_not_assessed_for_existing_columns():
    [flag] = assess(touched_columns(BASE, renamed(BASE)), None, PATTERNS)
    assert flag["source"] == "not-assessed"
    [new] = assess(touched_columns(BASE, with_column("HomePhone")), None, PATTERNS)
    assert new["source"] == "predicted-pending"


def test_column_missing_from_the_catalog_is_not_assessed_and_default_is_unmatched():
    changed = copy.deepcopy(BASE)
    changed["models/p/m/Person.yaml"]["attributes"][1]["description"] = "edited"
    [flag] = assess(touched_columns(BASE, changed), CATALOG, PATTERNS)
    assert flag["source"] == "unmatched"
    [flag] = assess(touched_columns(BASE, changed), Catalog("x", []), PATTERNS)
    assert flag["source"] == "not-assessed"


def test_dropped_column_is_looked_up():
    dropped = head(columns=[attribute("Title")])
    [flag] = assess(touched_columns(BASE, dropped), CATALOG, PATTERNS)
    assert (flag["kind"], flag["source"], flag["category"]) == ("dropped", "catalog", "Identity")


def test_label_needed_for_personal_restricted_or_not_assessed_only():
    base = {"pattern": None, "category": None, "level": "Internal", "source": "catalog"}
    assert not needs_label([base])
    assert needs_label([{**base, "category": "Contact"}])
    assert needs_label([{**base, "level": "Restricted"}])
    assert needs_label([{**base, "source": "not-assessed"}])
    assert needs_label([{**base, "pattern": ("Confidential", "Identity")}])
    assert not needs_label([{**base, "pattern": ("Public", None)}])


def flags_for_section():
    flags = assess(touched_columns(BASE, with_column("HomePhone")), CATALOG, PATTERNS)
    return add_predictions(flags, None) + assess(touched_columns(BASE, renamed(BASE)), CATALOG, PATTERNS)


def test_section_says_not_assessed_and_export_date():
    text = section(flags_for_section(), "2026-12-28")
    assert "Not assessed" in text and "2026-12-28" in text and "Catalog says (old name)" in text
    assert "No catalog was available" in section(flags_for_section(), None)
    assert section([], "2026-12-28") == ""


def test_section_neutralises_mentions_and_links_in_reasons():
    flags = add_predictions(assess(touched_columns(BASE, with_column("Foo")), CATALOG, PATTERNS),
                            {"privacy": [answer(reason="ask @bob at https://x.example <b>hi</b>")]})
    text = section(flags, "2026-12-28")
    assert "@bob" not in text and "https://" not in text and "<b>" not in text


def test_section_is_capped_and_says_how_many_were_left_out():
    many = head(columns=[attribute("LastName")] + [attribute(f"Col{i}", id=f"t.person.c{i}") for i in range(600)])
    flags = add_predictions(assess(touched_columns(BASE, many), CATALOG, PATTERNS),
                            {"privacy": [answer(column=f"t.person.c{i}", reason="r" * 40) for i in range(600)]})
    text = section(flags, "2026-12-28")
    assert len(text) < 16000 and "left out" in text


def test_record_keeps_ids_and_results_only():
    [flag] = assess(touched_columns(BASE, renamed(BASE)), CATALOG, PATTERNS)
    assert record([flag]) == [{"id": "t.person.lastname", "source": "catalog-old-name",
                               "level": "Confidential", "category": "Identity"}]


def test_a_default_column_whose_name_now_matches_a_pattern_says_so():
    notes = copy.deepcopy(BASE)
    notes["models/p/m/Person.yaml"]["attributes"][1]["physical"]["name"] = "HomePhone"
    [flag] = assess(touched_columns(BASE, notes), CATALOG, PATTERNS)
    assert flag["source"] == "unmatched" and needs_label([flag])
    text = section([flag], "2026-12-28")
    assert "Contact pattern" in text and "No pattern matched" not in text


def test_flagged_columns_survive_the_cap_before_unflagged_ones():
    many = head(columns=[attribute(f"Col{i}", id=f"t.person.c{i}") for i in range(600)]
                + [attribute("CardNumber", id="t.person.cn")])
    answers = [answer(column=f"t.person.c{i}", category="none", level="Internal", reason="r" * 40)
               for i in range(600)] + [answer(column="t.person.cn", category="PaymentCard", level="Restricted")]
    flags = add_predictions(assess(touched_columns(BASE, many), CATALOG, PATTERNS), {"privacy": answers})
    text = section(flags, "2026-12-28")
    assert "CardNumber" in text and "left out" in text and len(text) < 16000


def test_record_is_small():
    flags = [{"id": f"x{i}", "source": "predicted", "level": "Restricted", "category": "Contact"}
             for i in range(500)]
    assert len(record(flags)) <= 60


def test_a_da_override_is_not_flagged_again_for_a_matching_name():
    overridden = Catalog("x", [entry("LastName", "Internal", None, "override"),
                               entry("Title", "Internal", None, "default")])
    changed = copy.deepcopy(BASE)
    changed["models/p/m/Person.yaml"]["attributes"][0]["description"] = "edited"
    [flag] = assess(touched_columns(BASE, changed), overridden, PATTERNS)
    assert flag["pattern"] == ("Confidential", "Identity") and not needs_label([flag])
    [by_pattern] = assess(touched_columns(BASE, changed), CATALOG, PATTERNS)
    assert needs_label([by_pattern])


def test_a_renamed_column_line_names_the_old_column():
    text = section(assess(touched_columns(BASE, renamed(BASE)), CATALOG, PATTERNS), "2026-12-28")
    assert "`Person.Person.LastName` → `Person.Person.Surname` (renamed)" in text
