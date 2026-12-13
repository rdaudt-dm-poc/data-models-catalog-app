import yaml

from tools.erd_data import build_diagram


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

    model = build_diagram(head, head)["models"][0]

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

    d = build_diagram(base, head)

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

    model = build_diagram(head, head, title="PR 7")["models"][0]

    assert model["areas"] == {"Sales": ["aw.order"]}
    assert model["changed"] == [] and model["default"] == []


def with_column(t, ident, **phys):
    for a in t["attributes"]:
        if a["id"] == ident:
            a["physical"].update(phys)
    return t


KEY = "models/sqlserver/AW"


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

    d = build_diagram(head, head)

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
