import json

import pytest
import yaml

from test_erd_data import KEY, _chain, _rel, files, table, with_column
from tools.erd_data import build_diagram
from tools.erd_scope import (DETAIL_BELOW, HARD_CAP, MAX_DEPTH, WARN_AT, Scope, ScopeEmpty, ScopeError,
                             ScopeNeedsConfirmation, ScopeTooLarge, select)


def full(head, **kw):
    """The unpruned model dict, as select() sees it: a whole-model build."""
    return build_diagram(head, head, scope=Scope(whole_model=True, model="AW", **kw))["models"][0]


def sales_model():
    return files(table("SalesOrderHeader", schema="Sales"), table("SalesOrderDetail", schema="Sales"),
                 table("Customer", schema="Person"), manifest={"platform": "sqlserver", "subject_areas": {
                     "Sales": ["aw.salesorderheader", "aw.salesorderdetail"], "People": ["aw.customer"]}})


def ids(d):
    return {n["id"] for n in d["models"][0]["nodes"] if n["kind"] != "stub"}


def test_constants():
    assert (WARN_AT, HARD_CAP, DETAIL_BELOW, MAX_DEPTH) == (150, 1500, 100, 3)


def test_table_glob_is_case_insensitive_on_schema_dot_name():
    head = files(table("SalesOrderHeader", schema="Sales"), table("SalesOrderDetail", schema="Sales"),
                 table("Customer", schema="Person"))

    d = build_diagram(head, head, scope=Scope(model="AW", tables=("sales.salesorder*",), depth=0))

    assert ids(d) == {"aw.salesorderheader", "aw.salesorderdetail"}


def test_area_selects_its_objects():
    head = sales_model()

    d = build_diagram(head, head, scope=Scope(model="AW", areas=("People",), depth=0))

    assert ids(d) == {"aw.customer"}


def test_union_of_table_and_area():
    head = sales_model()

    d = build_diagram(head, head, scope=Scope(model="AW", areas=("People",), tables=("Sales.SalesOrderHeader",), depth=0))

    assert ids(d) == {"aw.customer", "aw.salesorderheader"}


def test_depth_adds_neighbours_and_stubs_mark_the_rest():
    head = files(*_chain("A", "B", "C", "D", "E"))

    model = build_diagram(head, head, scope=Scope(model="AW", tables=("S.C",), depth=1))["models"][0]

    assert {n["id"] for n in model["nodes"] if n["kind"] != "stub"} == {"aw.b", "aw.c", "aw.d"}
    assert {n["id"] for n in model["nodes"] if n["kind"] == "stub"} == {"aw.a", "aw.e"}
    assert {e["id"] for e in model["edges"]} == {"r.A", "r.B", "r.C", "r.D"}
    assert next(n for n in model["nodes"] if n["id"] == "aw.a")["columns"] == []


def test_depth_zero_has_stubs_for_direct_neighbours_only():
    head = files(*_chain("A", "B", "C", "D", "E"))

    model = build_diagram(head, head, scope=Scope(model="AW", tables=("S.C",), depth=0))["models"][0]

    assert {(n["id"], n["kind"] == "stub") for n in model["nodes"]} == {
        ("aw.c", False), ("aw.b", True), ("aw.d", True)}


def test_pattern_matching_nothing_raises_scope_empty():
    head = files(table("Order"))

    with pytest.raises(ScopeEmpty):
        build_diagram(head, head, scope=Scope(model="AW", tables=("Nope.*",)))
    with pytest.raises(ScopeEmpty):
        select(full(head), Scope(tables=("S.Order", "Nope.*")))


def test_unknown_area_raises_scope_empty():
    head = sales_model()

    with pytest.raises(ScopeEmpty):
        build_diagram(head, head, scope=Scope(model="AW", areas=("Nope",)))
    with pytest.raises(ScopeEmpty):
        select(full(head), Scope(areas=("Nope",)))


def test_unknown_model_raises_scope_empty():
    head = files(table("Order"))

    with pytest.raises(ScopeEmpty):
        build_diagram(head, head, scope=Scope(model="Nope", whole_model=True))


def test_pattern_may_match_in_only_one_of_several_models():
    head = {**files(table("Order"), model="AW"), **files(table("Fact"), model="DW")}

    d = build_diagram(head, head, scope=Scope(tables=("S.Fact",), depth=0))

    assert [m["key"] for m in d["models"]] == ["models/sqlserver/DW"]


@pytest.mark.parametrize("depth", [4, -1])
def test_depth_outside_range_is_rejected(depth):
    head = files(table("Order"))

    with pytest.raises(ScopeError):
        build_diagram(head, head, scope=Scope(model="AW", whole_model=True, depth=depth))
    with pytest.raises(ScopeError):
        select(full(head), Scope(whole_model=True, depth=depth))


def many(n):
    return files(*[table(f"T{i}") for i in range(n)])


def test_whole_model_of_151_tables_needs_confirmation_and_allow_large_passes():
    head = many(WARN_AT + 1)
    scope = Scope(model="AW", whole_model=True)

    with pytest.raises(ScopeNeedsConfirmation, match=r"151.*--allow-large"):
        build_diagram(head, head, scope=scope)
    d = build_diagram(head, head, scope=Scope(model="AW", whole_model=True, allow_large=True))
    assert d["models"][0]["scope"]["loaded"] == 151


def test_whole_model_of_150_tables_loads():
    head = many(WARN_AT)

    assert build_diagram(head, head, scope=Scope(model="AW", whole_model=True))["models"][0]["scope"]["loaded"] == 150


def test_whole_model_of_1501_tables_is_refused_even_with_allow_large():
    head = many(HARD_CAP + 1)

    with pytest.raises(ScopeTooLarge, match=r"1501.*(area|pattern)"):
        build_diagram(head, head, scope=Scope(model="AW", whole_model=True, allow_large=True))


def test_limits_count_loaded_tables_not_stubs():
    # One hub that points at 200 tables: depth 0 on the hub loads 1 table and draws 200 stubs.
    rels = [_rel(id=f"r.{i}", to=f"aw.t{i}") for i in range(200)]
    head = files(table("Hub", relationships=rels), *[table(f"T{i}") for i in range(200)])

    model = build_diagram(head, head, scope=Scope(model="AW", tables=("S.Hub",), depth=0))["models"][0]

    assert model["scope"]["loaded"] == 1 and len(model["nodes"]) == 201


def test_pr_scope_over_150_loads_but_over_1500_is_refused():
    big = many(WARN_AT + 50)
    d = build_diagram({}, big)
    assert d["models"][0]["scope"]["loaded"] == 200

    huge = many(HARD_CAP + 1)
    with pytest.raises(ScopeTooLarge):
        build_diagram({}, huge)


def test_explicit_changed_scope_over_150_still_asks():
    big = many(WARN_AT + 50)

    with pytest.raises(ScopeNeedsConfirmation):
        build_diagram({}, big, scope=Scope(changed=True))


def test_columns_are_embedded_only_for_loaded_tables():
    head = files(table("Order", columns=("ID", "SecretCol")), table("Other", columns=("HiddenCol",)))

    d = build_diagram(head, head, scope=Scope(model="AW", tables=("S.Order",), depth=0))

    (model,) = d["models"]
    assert [n["id"] for n in model["nodes"]] == ["aw.order"]
    assert "HiddenCol" not in json.dumps(d)
    assert {"id": "aw.other", "name": "S.Other", "area": ""} in model["index"]


def test_index_lists_every_object_of_the_model():
    head = sales_model()

    model = build_diagram(head, head, scope=Scope(model="AW", areas=("People",), depth=0))["models"][0]

    assert sorted((i["id"], i["name"], i["area"]) for i in model["index"]) == [
        ("aw.customer", "Person.Customer", "People"),
        ("aw.salesorderdetail", "Sales.SalesOrderDetail", "Sales"),
        ("aw.salesorderheader", "Sales.SalesOrderHeader", "Sales")]


def test_scope_description_and_counts():
    base = files(*_chain("A", "B", "C", "D", "E"))
    head = files(*_chain("A", "B", "C", "D", "E"))
    head["models/sqlserver/AW/S.C.yaml"] = yaml.safe_dump(with_column(
        _chain("A", "B", "C", "D", "E")[2], "aw.c.id", type="bigint"))

    model = build_diagram(base, head)["models"][0]

    assert model["scope"] == {"description": "changed + 1 hop", "loaded": 3, "total": 5}
    assert model["changed"] == ["aw.c"]


@pytest.mark.parametrize("scope, text", [
    (Scope(model="AW", whole_model=True), "whole model"),
    (Scope(model="AW", areas=("People",), depth=2), "area People + 2 hops"),
    (Scope(model="AW", tables=("S.A*", "S.B"), changed=True, depth=0), "changed + tables S.A*, S.B"),
])
def test_scope_description_variants(scope, text):
    head = sales_model() if "People" in text else files(*_chain("A", "B"))

    assert build_diagram(head, head, scope=scope)["models"][0]["scope"]["description"] == text


def test_model_with_nothing_selected_is_dropped():
    head = files(table("Order"))

    assert build_diagram(head, head)["models"] == []


def test_edges_between_unloaded_tables_are_pruned():
    head = files(*_chain("A", "B", "C", "D"))

    model = build_diagram(head, head, scope=Scope(model="AW", tables=("S.A",), depth=0))["models"][0]

    assert [e["id"] for e in model["edges"]] == ["r.A"]
    assert {n["id"] for n in model["nodes"]} == {"aw.a", "aw.b"}


def test_incoming_edge_from_unloaded_table_draws_a_stub():
    head = files(*_chain("A", "B"))

    model = build_diagram(head, head, scope=Scope(model="AW", tables=("S.B",), depth=0))["models"][0]

    assert {(n["id"], n["kind"]) for n in model["nodes"]} == {("aw.b", "table"), ("aw.a", "stub")}
    assert [e["id"] for e in model["edges"]] == ["r.A"]
    assert next(n for n in model["nodes"] if n["id"] == "aw.a")["name"] == "S.A"


def test_expand_terminates_on_cycle_and_self_loop_with_a_changed_object():
    base = files(table("Emp", relationships=[_rel(id="r.self", to="aw.emp")]),
                 table("A", relationships=[_rel(id="r.ab", to="aw.b")]),
                 table("B", relationships=[_rel(id="r.ba", to="aw.a")]))
    head = files(with_column(table("Emp", relationships=[_rel(id="r.self", to="aw.emp")]), "aw.emp.id", type="bigint"),
                 with_column(table("A", relationships=[_rel(id="r.ab", to="aw.b")]), "aw.a.id", type="bigint"),
                 table("B", relationships=[_rel(id="r.ba", to="aw.a")]))

    model = build_diagram(base, head, scope=Scope(model="AW", changed=True, depth=3))["models"][0]

    assert {n["id"] for n in model["nodes"]} == {"aw.emp", "aw.a", "aw.b"}
    assert model["scope"]["loaded"] == 3


def test_exactly_1500_loaded_tables_load_with_allow_large():
    head = many(HARD_CAP)

    d = build_diagram(head, head, scope=Scope(model="AW", whole_model=True, allow_large=True))

    assert d["models"][0]["scope"]["loaded"] == HARD_CAP


def test_exactly_1500_loaded_tables_ask_without_allow_large():
    head = many(HARD_CAP)

    with pytest.raises(ScopeNeedsConfirmation):
        build_diagram(head, head, scope=Scope(model="AW", whole_model=True))


def test_area_in_only_one_of_two_models_loads_that_model_without_error():
    head = {**files(table("Order"), model="AW", manifest={"platform": "sqlserver", "subject_areas": {"Sales": ["aw.order"]}}),
            **files(table("Fact"), model="DW")}

    d = build_diagram(head, head, scope=Scope(areas=("Sales",), depth=0))

    assert [m["key"] for m in d["models"]] == ["models/sqlserver/AW"]


def test_scope_without_a_model_checks_the_total_over_all_models():
    half = HARD_CAP // 2 + 1
    head = {**files(*[table(f"T{i}") for i in range(half)], model="AW"),
            **files(*[table(f"T{i}") for i in range(half)], model="DW")}

    with pytest.raises(ScopeTooLarge):
        build_diagram(head, head, scope=Scope(whole_model=True, allow_large=True))


def test_expand_lives_in_the_scope_module():
    from tools import erd_data, erd_scope

    assert erd_data.expand is erd_scope.expand
    assert erd_scope.expand({"a"}, [{"from": "a", "to": "b"}], 1) == {"a", "b"}
