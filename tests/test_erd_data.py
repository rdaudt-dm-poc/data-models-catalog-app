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

    model = build_diagram({}, head, title="PR 7")["models"][0]

    assert model["areas"] == {"Sales": ["aw.order"]}
    assert model["changed"] == [] and model["default"] == []
