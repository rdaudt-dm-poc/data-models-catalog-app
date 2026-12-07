import json

import pytest
import yaml

from tools.migrate_layout import main, migrate_lineage, migrate_models


def _table(schema, name, area=None, kind="table"):
    table = {
        "id": f"aw.{schema.lower()}.{name.lower()}",
        "kind": kind,
        "logical": {"name": name, "description": f"{name} object."},
        "physical": {"platform": "sqlserver", "service": "svc", "database": "AW",
                     "schema": schema, "name": name},
        "owner": "team",
    }
    if area:
        table["subject_area"] = area
    table["attributes"] = [{
        "id": f"aw.{schema.lower()}.{name.lower()}.col",
        "logical": {"name": "Col", "description": "A column."},
        "physical": {"name": "Col", "type": "int"},
    }]
    return table


def _old():
    tables = [_table("Sales", "Address", "Sales"), _table("Person", "Address", "Person"),
              _table("Person", "vAddress", "Person", kind="view")]
    return {f"models/AW/{t['physical']['schema']}/{t['physical']['name']}.yaml":
            yaml.safe_dump(t, sort_keys=False) for t in tables}


def test_migrate_models_writes_the_new_layout():
    new = migrate_models(_old())
    assert set(new) == {"models/sqlserver/AW/Sales.Address.yaml",
                        "models/sqlserver/AW/Person.Address.yaml",
                        "models/sqlserver/AW/Person.vAddress.yaml",
                        "models/sqlserver/AW/model.yaml"}


def test_migrated_tables_are_reshaped():
    table = yaml.safe_load(migrate_models(_old())["models/sqlserver/AW/Sales.Address.yaml"])
    assert "subject_area" not in table
    assert "platform" not in table["physical"]
    assert table["physical"]["database"] == "AW"
    assert table["logical"] == {"name": "Address"}
    assert table["description"] == "Address object."
    attribute = table["attributes"][0]
    assert attribute["logical"] == {"name": "Col"}
    assert attribute["description"] == "A column."
    assert list(table) == ["id", "kind", "logical", "description", "physical", "owner", "attributes"]


def test_manifest_groups_sorted_ids_by_subject_area():
    manifest = yaml.safe_load(migrate_models(_old())["models/sqlserver/AW/model.yaml"])
    assert manifest == {"platform": "sqlserver",
                        "subject_areas": {"Sales": ["aw.sales.address"],
                                          "Person": ["aw.person.address", "aw.person.vaddress"]}}


def test_migrate_lineage_rewrites_fqns_to_ids():
    old_models = {p: yaml.safe_load(t) for p, t in _old().items()}
    lineage = {"edges": [{"from": "AW.Sales.Address", "to": "AW.Person.vAddress", "synthetic": False}],
               "consumers": [{"name": "R", "reads": "AW.Person.Address"}]}
    out = migrate_lineage(lineage, old_models)
    assert out["edges"] == [{"from": "aw.sales.address", "to": "aw.person.vaddress", "synthetic": False}]
    assert out["consumers"][0]["reads"] == "aw.person.address"
    assert lineage["edges"][0]["from"] == "AW.Sales.Address"


def test_migrate_lineage_names_an_fqn_with_no_model():
    old_models = {p: yaml.safe_load(t) for p, t in _old().items()}
    lineage = {"edges": [{"from": "AW.Sales.Nope", "to": "AW.Sales.Address"}], "consumers": []}
    with pytest.raises(ValueError, match="AW.Sales.Nope"):
        migrate_lineage(lineage, old_models)


def test_cli_moves_files_and_rewrites_lineage(tmp_path):
    for path, text in _old().items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    lineage = tmp_path / "lineage.json"
    lineage.write_text(json.dumps({"edges": [{"from": "AW.Sales.Address", "to": "AW.Person.Address"}],
                                   "consumers": []}), encoding="utf-8")
    assert main([str(tmp_path), "--lineage", str(lineage)]) == 0
    found = sorted(p.relative_to(tmp_path).as_posix() for p in (tmp_path / "models").rglob("*.yaml"))
    assert found == ["models/sqlserver/AW/Person.Address.yaml", "models/sqlserver/AW/Person.vAddress.yaml",
                     "models/sqlserver/AW/Sales.Address.yaml", "models/sqlserver/AW/model.yaml"]
    assert not (tmp_path / "models" / "AW" / "Sales").exists()
    edge = json.loads(lineage.read_text(encoding="utf-8"))["edges"][0]
    assert edge == {"from": "aw.sales.address", "to": "aw.person.address"}


def test_migrated_files_keep_the_extractor_style():
    view = _table("Person", "vAddress", kind="view")
    view["sql"] = "CREATE VIEW [Person].[vAddress]\nAS\nSELECT 1\n"
    new = migrate_models({"models/AW/Person/vAddress.yaml": yaml.safe_dump(view)})
    text = new["models/sqlserver/AW/Person.vAddress.yaml"]
    assert "sql: |\n  CREATE VIEW [Person].[vAddress]\n  AS\n" in text
