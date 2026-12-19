import yaml

from tools.erd_data import build_diagram, expand
from tools.erd_scope import Scope


def column(name, ident):
    return {"id": ident, "logical": {"name": name}, "description": "x",
            "physical": {"name": name, "type": "int", "nullable": False}}


def table(name, columns=("ID",), kind="table", primary=(), relationships=(), depends_on=None, schema="S"):
    t = {"id": f"aw.{name.lower()}", "kind": kind, "logical": {"name": name}, "description": "x",
         "physical": {"schema": schema, "name": name},
         "attributes": [column(c, f"aw.{name.lower()}.{c.lower()}") for c in columns],
         "keys": {"primary": list(primary), "unique": []}, "relationships": list(relationships)}
    if depends_on is not None:
        t["depends_on"] = depends_on
    return t


def files(*items, model="AW", manifest=None):
    out = {f"models/sqlserver/{model}/S.{t['physical']['name']}.yaml": yaml.safe_dump(t) for t in items}
    if manifest is not None:
        out[f"models/sqlserver/{model}/model.yaml"] = yaml.safe_dump(manifest)
    return out


def node(diagram, key, ident):
    model = next(m for m in diagram["models"] if m["key"] == key)
    return next(n for n in model["nodes"] if n["id"] == ident)


def test_one_model_per_directory():
    head = {**files(table("Order"), model="AW"), **files(table("Fact"), model="DW")}

    diagram = build_diagram({}, head)

    assert sorted(m["key"] for m in diagram["models"]) == ["models/sqlserver/AW", "models/sqlserver/DW"]


def test_nodes_carry_columns_and_primary_key():
    head = files(table("Order", columns=("OrderID", "Note"), primary=["OrderID"]))

    n = node(build_diagram({}, head), "models/sqlserver/AW", "aw.order")

    assert n["name"] == "S.Order" and n["kind"] == "table"
    assert {c["name"]: c["pk"] for c in n["columns"]} == {"OrderID": True, "Note": False}


def test_relationship_becomes_edge():
    rel = {"id": "aw.rel.order__customer", "to": "aw.customer",
           "columns": {"CustomerID": "CustomerID"}, "cardinality": "many-to-one"}
    head = files(table("Order", columns=("CustomerID",), relationships=[rel]), table("Customer"))

    model = build_diagram(head, head, scope=WHOLE)["models"][0]

    (edge,) = model["edges"]
    assert edge["columns"] == [["CustomerID", "CustomerID"]]
    assert (edge["cardinality"], edge["kind"], edge["from"], edge["to"]) == (
        "many-to-one", "relationship", "aw.order", "aw.customer")
    assert edge["id"] == "aw.rel.order__customer" and edge["status"] == "unchanged"


def test_view_depends_on_becomes_edge():
    head = files(table("Order"), table("vOrder", kind="view", depends_on=["aw.order"]))

    (edge,) = build_diagram({}, head)["models"][0]["edges"]

    assert (edge["kind"], edge["from"], edge["to"]) == ("depends_on", "aw.vorder", "aw.order")
    assert edge["id"] == "aw.vorder--depends_on--aw.order"


def test_removed_table_is_kept_as_ghost():
    base = files(table("Old"), table("Keep"))
    head = files(table("Keep"), table("New"))

    d = build_diagram(base, head, scope=WHOLE)

    assert node(d, "models/sqlserver/AW", "aw.old")["status"] == "removed"
    assert node(d, "models/sqlserver/AW", "aw.new")["status"] == "added"
    assert node(d, "models/sqlserver/AW", "aw.keep")["status"] == "unchanged"


def test_removed_column_and_relationship_are_ghosts():
    rel = {"id": "r1", "to": "aw.customer", "columns": {"CustomerID": "ID"}, "cardinality": "many-to-one"}
    base = files(table("Order", columns=("ID", "Gone", "CustomerID"), relationships=[rel]), table("Customer"))
    head = files(table("Order", columns=("ID", "Fresh", "CustomerID")), table("Customer"))

    model = build_diagram(base, head)["models"][0]

    cols = {c["name"]: c["status"] for c in node(build_diagram(base, head), "models/sqlserver/AW", "aw.order")["columns"]}
    assert cols == {"ID": "unchanged", "Fresh": "added", "CustomerID": "unchanged", "Gone": "removed"}
    assert [(e["id"], e["status"]) for e in model["edges"]] == [("r1", "removed")]


def test_deleted_model_is_all_ghosts():
    d = build_diagram(files(table("Order")), {})

    (model,) = d["models"]
    assert [n["status"] for n in model["nodes"]] == ["removed"]
    assert all(c["status"] == "removed" for c in model["nodes"][0]["columns"])


def test_areas_come_from_manifest():
    manifest = {"platform": "sqlserver", "subject_areas": {"Sales": ["aw.order"]}}
    head = files(table("Order"), manifest=manifest)

    model = build_diagram(head, head, title="PR 7", scope=WHOLE)["models"][0]

    assert model["areas"] == {"Sales": ["aw.order"]}
    assert model["changed"] == [] and model["default"] == []


def with_column(t, ident, **phys):
    for a in t["attributes"]:
        if a["id"] == ident:
            a["physical"].update(phys)
    return t


KEY = "models/sqlserver/AW"
WHOLE = Scope(whole_model=True)  # unchanged objects are only loaded by an explicit scope


def test_type_change_marks_column_and_object():
    base = files(with_column(table("Order"), "aw.order.id", type="int"))
    head = files(with_column(table("Order"), "aw.order.id", type="bigint"))

    d = build_diagram(base, head)
    n = node(d, KEY, "aw.order")

    (col,) = n["columns"]
    assert col["marks"] == ["type_widened"] and col["detail"] == "int to bigint"
    assert col["status"] == "changed" and n["status"] == "changed"
    assert "aw.order" in d["models"][0]["changed"]
    assert n["marks"][0]["breaking"] is False


def test_narrowing_mark_is_breaking():
    base = files(with_column(table("Order"), "aw.order.id", type="bigint"))
    head = files(with_column(table("Order"), "aw.order.id", type="int"))

    n = node(build_diagram(base, head), KEY, "aw.order")

    assert [(m["kind"], m["element"], m["breaking"]) for m in n["marks"]] == [
        ("type_narrowed", "aw.order.id", True)]


def test_renamed_column_is_drawn_once_at_new_name():
    base = files(table("Order", columns=("OldName",)))
    head_t = table("Order", columns=("OldName",))
    head_t["attributes"][0]["physical"]["name"] = "NewName"

    n = node(build_diagram(base, files(head_t)), KEY, "aw.order")

    (col,) = n["columns"]
    assert (col["name"], col["status"], col["detail"]) == ("NewName", "renamed", "was OldName")


def test_renamed_object_status():
    base = files(table("Order"))
    head_t = table("Order")
    head_t["physical"]["schema"] = "Other"

    d = build_diagram(base, {"models/sqlserver/AW/Other.Order.yaml": yaml.safe_dump(head_t)})

    assert node(d, KEY, "aw.order")["status"] == "renamed"
    assert "aw.order" in d["models"][0]["changed"]


def test_relationship_change_is_marked():
    rel = {"id": "r1", "to": "aw.customer", "columns": {"A": "ID"}, "cardinality": "many-to-one"}
    base = files(table("Order", columns=("A", "B"), relationships=[rel]), table("Customer"))
    head = files(table("Order", columns=("A", "B"), relationships=[{**rel, "columns": {"B": "ID"}}]),
                 table("Customer"))

    (edge,) = build_diagram(base, head)["models"][0]["edges"]

    assert edge["status"] == "changed" and edge["columns"] == [["B", "ID"]]


def test_pr_that_only_deletes_a_whole_model():
    d = build_diagram(files(table("Order"), table("Item")), {})

    (model,) = d["models"]
    assert {n["status"] for n in model["nodes"]} == {"removed"}
    assert sorted(model["changed"]) == ["aw.item", "aw.order"]


def test_unchanged_model_has_empty_changed():
    head = files(table("Order"), table("Item"))

    d = build_diagram(head, head, scope=WHOLE)

    assert d["models"][0]["changed"] == []
    assert all(n["marks"] == [] for n in d["models"][0]["nodes"])


def test_removed_column_keeps_base_primary_key_flag():
    base = files(table("Order", columns=("ID", "Gone"), primary=["Gone"]))
    head = files(table("Order", columns=("ID",), primary=["ID"]))

    cols = {c["name"]: c["pk"] for c in node(build_diagram(base, head), KEY, "aw.order")["columns"]}

    assert cols == {"ID": True, "Gone": True}


def _rel(**kw):
    return {"id": "r1", "to": "aw.customer", "columns": {"A": "ID"}, "cardinality": "many-to-one", **kw}


def test_relationship_only_change_puts_both_ends_in_changed():
    base = files(table("Order", columns=("A", "B"), relationships=[_rel()]), table("Customer"))
    head = files(table("Order", columns=("A", "B"), relationships=[_rel(columns={"B": "ID"})]), table("Customer"))

    model = build_diagram(base, head)["models"][0]

    assert model["changed"] == ["aw.order", "aw.customer"]
    assert {n["status"] for n in model["nodes"]} == {"unchanged"}


def test_added_and_removed_relationship_and_depends_on_count_as_changed():
    plain = files(table("Order"), table("Customer"))
    with_rel = files(table("Order", relationships=[_rel(columns={"ID": "ID"})]), table("Customer"))
    assert build_diagram(plain, with_rel)["models"][0]["changed"] == ["aw.order", "aw.customer"]
    assert build_diagram(with_rel, plain)["models"][0]["changed"] == ["aw.order", "aw.customer"]
    view = files(table("Order"), table("vOrder", kind="view", depends_on=["aw.order"]))
    view0 = files(table("Order"), table("vOrder", kind="view", depends_on=[]))
    assert set(build_diagram(view0, view)["models"][0]["changed"]) == {"aw.vorder", "aw.order"}


def test_edge_status_changed_when_target_or_cardinality_differs():
    base = files(table("Order", relationships=[_rel()]), table("Customer"), table("Other"))
    for change in ({"to": "aw.other"}, {"cardinality": "one-to-one"}):
        head = files(table("Order", relationships=[_rel(**change)]), table("Customer"), table("Other"))
        (edge,) = build_diagram(base, head)["models"][0]["edges"]
        assert edge["status"] == "changed"


def _chain(*names):
    rels = {n: [{"id": f"r.{n}", "to": f"aw.{m.lower()}", "columns": {"ID": "ID"}, "cardinality": "many-to-one"}]
            for n, m in zip(names, names[1:])}
    return [table(n, relationships=rels.get(n, [])) for n in names]


def test_default_is_changed_plus_one_hop():
    base = files(*_chain("A", "B", "C", "D"))
    head = files(*_chain("A", "B", "C", "D"))
    head["models/sqlserver/AW/S.B.yaml"] = yaml.safe_dump(with_column(
        table("B", relationships=[{"id": "r.B", "to": "aw.c", "columns": {"ID": "ID"}, "cardinality": "many-to-one"}]),
        "aw.b.id", type="bigint"))

    model = build_diagram(base, head)["models"][0]

    assert set(model["default"]) == {"aw.a", "aw.b", "aw.c"}


def test_view_is_a_neighbour_through_depends_on():
    base = files(table("Order"), table("vOrder", kind="view", depends_on=["aw.order"]))
    head = files(with_column(table("Order"), "aw.order.id", type="bigint"),
                 table("vOrder", kind="view", depends_on=["aw.order"]))

    assert set(build_diagram(base, head)["models"][0]["default"]) == {"aw.order", "aw.vorder"}


def test_large_model_default_stays_small():
    tables = [table(f"T{i}") for i in range(300)]
    tables[1] = table("T1", relationships=[_rel(id="r.a", to="aw.t0"), _rel(id="r.b", to="aw.t2")])
    base = files(*tables)
    tables[1] = with_column(tables[1], "aw.t1.id", type="bigint")
    model = build_diagram(base, files(*tables))["models"][0]

    assert set(model["default"]) == {"aw.t0", "aw.t1", "aw.t2"}
    assert model["scope"]["total"] == 300 and len(model["index"]) == 300


def test_cross_model_reference_adds_stub_in_referencing_model():
    rel = _rel(to="dw.customer")
    head = {**files(table("Order", relationships=[rel]), model="AW"),
            **files({**table("Customer"), "id": "dw.customer"}, model="DW")}

    d = build_diagram(head, head, scope=WHOLE)
    aw = next(m for m in d["models"] if m["key"] == "models/sqlserver/AW")
    stub = next(n for n in aw["nodes"] if n["id"] == "dw.customer")

    assert (stub["kind"], stub["columns"], stub["name"]) == ("stub", [], "dw.customer")
    assert [e["to"] for e in aw["edges"]] == ["dw.customer"]
    assert [n["id"] for n in next(m for m in d["models"] if m["key"] == "models/sqlserver/DW")["nodes"]] == ["dw.customer"]


def test_missing_target_becomes_stub_not_error():
    head = files(table("Order", relationships=[_rel(to="nowhere.x")]))

    model = build_diagram(head, head, scope=WHOLE)["models"][0]

    assert {n["id"]: n["kind"] for n in model["nodes"]} == {"aw.order": "table", "nowhere.x": "stub"}


def test_self_reference_and_two_table_cycle_are_kept():
    head = files(table("Emp", relationships=[_rel(id="r.self", to="aw.emp")]),
                 table("A", relationships=[_rel(id="r.ab", to="aw.b")]),
                 table("B", relationships=[_rel(id="r.ba", to="aw.a")]))

    model = build_diagram(head, head, scope=WHOLE)["models"][0]

    assert {(e["from"], e["to"]) for e in model["edges"]} == {("aw.emp", "aw.emp"), ("aw.a", "aw.b"), ("aw.b", "aw.a")}
    assert all(n["kind"] != "stub" for n in model["nodes"])


def test_expand_depth_zero_returns_the_seed_and_depth_two_reaches_two_hops():
    edges = [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}, {"from": "c", "to": "d"}]

    assert expand({"a"}, edges, 0) == {"a"}
    assert expand({"a"}, edges, 2) == {"a", "b", "c"}
    assert expand({"d", "ghost"}, edges, 1) == {"d", "c", "ghost"}


def test_no_changes_means_empty_default():
    head = files(*_chain("A", "B"))

    assert build_diagram(head, head, scope=WHOLE)["models"][0]["default"] == []


def test_two_edges_to_the_same_missing_target_make_one_stub():
    head = files(table("A", relationships=[_rel(id="r.a", to="gone.x")]),
                 table("B", relationships=[_rel(id="r.b", to="gone.x")]))

    model = build_diagram(head, head, scope=Scope(model="AW", whole_model=True))["models"][0]

    assert [n["id"] for n in model["nodes"] if n["kind"] == "stub"] == ["gone.x"]
    assert len(model["edges"]) == 2


def test_added_edge_to_missing_target_keeps_stubs_out_of_changed_but_draws_them_by_default():
    base = files(table("Order"))
    head = files(table("Order", relationships=[_rel(id="r.new", to="gone.x")]))

    model = build_diagram(base, head)["models"][0]

    assert model["changed"] == ["aw.order"]
    assert set(model["default"]) == {"aw.order", "gone.x"}
    assert {n["id"]: n["kind"] for n in model["nodes"]} == {"aw.order": "table", "gone.x": "stub"}
    assert all(i["id"] != "gone.x" for i in model["index"])


def test_default_terminates_on_two_table_cycle_and_self_loop_with_a_changed_object():
    def tables(wide):
        a = table("A", relationships=[_rel(id="r.ab", to="aw.b")])
        return files(with_column(a, "aw.a.id", type="bigint" if wide else "int"),
                     table("B", relationships=[_rel(id="r.ba", to="aw.a")]),
                     table("Emp", relationships=[_rel(id="r.self", to="aw.emp")]))

    model = build_diagram(tables(False), tables(True))["models"][0]

    assert model["changed"] == ["aw.a"]
    assert set(model["default"]) == {"aw.a", "aw.b"}


class FakeLineage:
    def __init__(self, edges=(), consumers=()):
        self._edges, self._consumers = list(edges), list(consumers)

    def downstream(self, ident):
        return [e for e in self._edges if e["from"] == ident]

    def consumers(self, ident):
        return [c for c in self._consumers if c["reads"] == ident]


def test_impact_hits_attach_to_the_changed_node():
    view = table("vOrder", columns=(), kind="view", depends_on=["aw.order"])
    view["sql"] = "SELECT Note FROM S.[Order]"
    base = files(table("Order", columns=("ID", "Note")), view)
    head = files(table("Order", columns=("ID",)), view)
    graph = FakeLineage(
        [{"from": "aw.order", "to": "aw.vorder", "synthetic": False},
         {"from": "aw.order", "to": "aw.vorder", "synthetic": False}],
        [{"name": "Report", "reads": "aw.order", "select_star": True, "tolerance": "strict", "synthetic": True}])

    d = build_diagram(base, head, lineage=graph, scope=WHOLE)

    n = node(d, KEY, "aw.order")
    assert n["impact"] == [{"name": "aw.vorder", "kind": "view", "uses": True},
                           {"name": "Report", "kind": "consumer", "uses": True}]
    assert node(d, KEY, "aw.vorder")["impact"] == []
    assert any(m["breaking"] for m in n["marks"])
    assert d["notes"] == []


def test_missing_lineage_adds_a_note_and_no_impact():
    base = files(table("Order", columns=("ID", "Note")))
    head = files(table("Order", columns=("ID",)))

    d = build_diagram(base, head, lineage=None)

    assert node(d, KEY, "aw.order")["impact"] == []
    assert d["notes"] == ["Impact omitted: lineage is not available."]


# --- merge_since ---

def _since_pair(base, since, head, **kw):
    from tools.erd_data import merge_since
    return (merge_since(build_diagram(base, head, **kw), build_diagram(since, head, **kw)),
            build_diagram(base, head, **kw), build_diagram(since, head, **kw))


def _add_col(t, name):
    t["attributes"].append(column(name, f"{t['id']}.{name.lower()}"))
    return t


def test_since_marks_an_added_column_and_leaves_others_unmarked():
    base = files(table("Order", columns=("ID",)), table("Other"))
    head = files(_add_col(table("Order", columns=("ID",)), "Note"), table("Other"))

    merged, _, _ = _since_pair(base, base, head, scope=WHOLE)

    order = node(merged, KEY, "aw.order")
    assert order["since"] == "changed"
    cols = {c["name"]: c.get("since") for c in order["columns"]}
    assert cols == {"ID": None, "Note": "added"}
    assert "since" not in node(merged, KEY, "aw.other")
    assert merged["models"][0]["since"] == {"nodes": ["aw.order"], "count": 2}


def test_a_table_added_then_deleted_since_is_a_ghost():
    base = files(table("Keep"))
    since = files(table("Keep"), table("Temp"))
    head = files(table("Keep"))

    merged, diagram, _ = _since_pair(base, since, head, scope=WHOLE)

    ghost = node(merged, KEY, "aw.temp")
    assert ghost["status"] == "removed" and ghost["since"] == "removed"
    assert ghost["marks"] == [] and ghost["impact"] == []
    assert all(c["status"] == "removed" for c in ghost["columns"])
    assert "aw.temp" not in [n["id"] for n in diagram["models"][0]["nodes"]]
    assert "aw.temp" not in merged["models"][0]["changed"]
    assert "aw.temp" in merged["models"][0]["since"]["nodes"]


def test_a_column_removed_since_is_a_ghost_column():
    base = files(table("Order", columns=("ID",)))
    since = files(table("Order", columns=("ID", "Gone")))
    head = files(table("Order", columns=("ID",)))

    merged, _, _ = _since_pair(base, since, head, scope=WHOLE)

    cols = {c["name"]: (c["status"], c.get("since")) for c in node(merged, KEY, "aw.order")["columns"]}
    assert cols == {"ID": ("unchanged", None), "Gone": ("removed", "removed")}


def test_merge_does_not_mutate_its_input():
    import copy
    from tools.erd_data import merge_since
    base = files(table("Order", columns=("ID",)))
    since = files(table("Order", columns=("ID", "Gone")), table("Temp"))
    head = files(_add_col(table("Order", columns=("ID",)), "Note"))
    diagram = build_diagram(base, head, scope=WHOLE)
    since_diagram = build_diagram(since, head, scope=WHOLE)
    before = copy.deepcopy((diagram, since_diagram))

    merge_since(diagram, since_diagram)

    assert (diagram, since_diagram) == before


def test_identical_since_adds_no_marks():
    base = files(table("Order", columns=("ID",)))
    head = files(_add_col(table("Order", columns=("ID",)), "Note"))

    merged, _, _ = _since_pair(base, head, head)

    n = node(merged, KEY, "aw.order")
    assert "since" not in n and all("since" not in c for c in n["columns"])
    assert merged["models"][0]["since"] == {"nodes": [], "count": 0}


def test_stubs_get_no_marks_and_a_model_missing_since_is_empty():
    from tools.erd_data import merge_since
    rel = {"id": "r1", "to": "aw.customer", "columns": {"ID": "ID"}, "cardinality": "many-to-one"}
    base = files(table("Order"))
    head = files(table("Order", relationships=[rel]))
    diagram = build_diagram(base, head)
    since_diagram = build_diagram(base, head)
    since_diagram["models"][0]["nodes"].append(
        {"id": "aw.zzz", "name": "aw.zzz", "schema": "", "kind": "stub", "status": "removed",
         "columns": [], "marks": [], "impact": []})

    merged = merge_since(diagram, since_diagram)
    stub = node(merged, KEY, "aw.customer")
    assert stub["kind"] == "stub" and "since" not in stub
    assert "aw.zzz" not in [n["id"] for n in merged["models"][0]["nodes"]]
    assert merged["models"][0]["edges"][0]["since"] == "added"

    gone = {**since_diagram, "models": []}
    merged = merge_since(diagram, gone)
    assert merged["models"][0]["since"] == {"nodes": [], "count": 0}
    assert "since" not in node(merged, KEY, "aw.order")
