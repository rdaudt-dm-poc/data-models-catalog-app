import json

import pytest
import yaml

from tools.migrate_ids import main, migrate_data, migrate_models, new_id


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _build(tmp_path, second_prefix="aw"):
    folder = tmp_path / "models" / "sqlserver" / "Db"
    _write(folder / "Sales.Address.yaml", {
        "id": "aw.sales.address",
        "attributes": [{"id": "aw.sales.address.address_id"}],
        "relationships": [{"id": "aw.rel.address__state", "to": "aw.sales.state"}],
    })
    _write(folder / "Sales.v_x.yaml", {
        "id": f"{second_prefix}.sales.v_x",
        "depends_on": ["aw.sales.address"],
    })
    _write(folder / "model.yaml", {
        "platform": "sqlserver",
        "subject_areas": {"Sales": ["aw.sales.address", "aw.sales.v_x"]},
    })
    return folder


def test_new_id_prepends_platform_once():
    assert new_id("aw.sales.a", "sqlserver", {"aw"}) == "sqlserver.aw.sales.a"
    assert new_id("sqlserver.aw.sales.a", "sqlserver", {"aw"}) == "sqlserver.aw.sales.a"
    assert new_id("zz.sales.a", "sqlserver", {"aw"}) == "zz.sales.a"


def test_models_get_platform_in_every_id_field(tmp_path):
    folder = _build(tmp_path)
    assert migrate_models(tmp_path) == {"aw": "sqlserver"}
    addr = yaml.safe_load((folder / "Sales.Address.yaml").read_text(encoding="utf-8"))
    view = yaml.safe_load((folder / "Sales.v_x.yaml").read_text(encoding="utf-8"))
    manifest = yaml.safe_load((folder / "model.yaml").read_text(encoding="utf-8"))
    assert addr["id"] == "sqlserver.aw.sales.address"
    assert addr["attributes"][0]["id"].startswith("sqlserver.aw.")
    assert addr["relationships"][0]["id"] == "sqlserver.aw.rel.address__state"
    assert addr["relationships"][0]["to"] == "sqlserver.aw.sales.state"
    assert view["depends_on"] == ["sqlserver.aw.sales.address"]
    assert all(i.startswith("sqlserver.aw.") for i in manifest["subject_areas"]["Sales"])
    assert list(manifest)[:2] == ["platform", "prefix"]
    assert manifest["prefix"] == "aw"


def test_second_run_changes_nothing(tmp_path):
    folder = _build(tmp_path)
    migrate_models(tmp_path)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    assert migrate_models(tmp_path) == {"aw": "sqlserver"}
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_mixed_first_segments_in_a_model_is_refused(tmp_path):
    _build(tmp_path, second_prefix="other")
    with pytest.raises(ValueError, match="Db"):
        migrate_models(tmp_path)


def test_lineage_and_exceptions_are_rewritten(tmp_path):
    lineage = tmp_path / "lineage.json"
    lineage.write_text(json.dumps({
        "edges": [{"from": "aw.a.x", "to": "aw.a.y"}],
        "consumers": [{"name": "r", "reads": "aw.a.y"}],
    }), encoding="utf-8")
    exceptions = tmp_path / "exceptions.yaml"
    exceptions.write_text(
        "# header\n# more\n"
        "- rule: N-02\n  element: '*.rowguid'\n  reason: r\n"
        "- rule: N-03\n  element: aw.a.x.col\n  reason: r\n",
        encoding="utf-8")
    migrate_data({"aw": "sqlserver"}, lineage, exceptions)
    data = json.loads(lineage.read_text(encoding="utf-8"))
    assert data["edges"][0] == {"from": "sqlserver.aw.a.x", "to": "sqlserver.aw.a.y"}
    assert data["consumers"][0]["reads"] == "sqlserver.aw.a.y"
    text = exceptions.read_text(encoding="utf-8")
    assert text.startswith("# header\n# more\n")
    items = yaml.safe_load(text)
    assert items[0]["element"] == "*.rowguid"
    assert items[1]["element"] == "sqlserver.aw.a.x.col"


def test_cli(tmp_path):
    _build(tmp_path)
    assert main([str(tmp_path)]) == 0


def test_existing_prefix_with_a_stray_segment_is_refused(tmp_path):
    folder = _build(tmp_path, second_prefix="other")
    m = yaml.safe_load((folder / "model.yaml").read_text(encoding="utf-8"))
    m["prefix"] = "aw"
    _write(folder / "model.yaml", m)
    with pytest.raises(ValueError, match="Db"):
        migrate_models(tmp_path)


def test_refusal_leaves_earlier_models_untouched(tmp_path):
    first = tmp_path / "models" / "oracle" / "A"
    _write(first / "S.t.yaml", {"id": "oa.s.t"})
    _write(first / "model.yaml", {"platform": "oracle", "subject_areas": {"S": ["oa.s.t"]}})
    bad = tmp_path / "models" / "sqlserver" / "Db"
    _write(bad / "S.a.yaml", {"id": "aw.s.a"})
    _write(bad / "S.b.yaml", {"id": "zz.s.b"})
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.yaml")}
    with pytest.raises(ValueError, match="Db"):
        migrate_models(tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.yaml")} == before


def test_cross_model_references_use_the_other_models_platform(tmp_path):
    a = tmp_path / "models" / "oracle" / "A"
    _write(a / "S.t.yaml", {"id": "oa.s.t"})
    _write(a / "model.yaml", {"platform": "oracle", "subject_areas": {}})
    b = tmp_path / "models" / "sqlserver" / "Db"
    _write(b / "S.v.yaml", {"id": "aw.s.v", "depends_on": ["oa.s.t"],
                            "relationships": [{"id": "aw.rel.v__t", "to": "oa.s.t"}]})
    _write(b / "model.yaml", {"platform": "sqlserver", "subject_areas": {"S": ["aw.s.v", "oa.s.t"]}})
    migrate_models(tmp_path)
    v = yaml.safe_load((b / "S.v.yaml").read_text(encoding="utf-8"))
    assert v["depends_on"] == ["oracle.oa.s.t"]
    assert v["relationships"][0]["to"] == "oracle.oa.s.t"
    m = yaml.safe_load((b / "model.yaml").read_text(encoding="utf-8"))
    assert m["subject_areas"]["S"] == ["sqlserver.aw.s.v", "oracle.oa.s.t"]


def test_model_file_that_is_not_a_mapping_is_refused_before_writing(tmp_path):
    folder = tmp_path / "models" / "sqlserver" / "Db"
    _write(folder / "S.a.yaml", {"id": "aw.s.a"})
    _write(folder / "S.b.yaml", ["not", "a", "mapping"])
    _write(folder / "model.yaml", {"platform": "sqlserver"})
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.yaml")}
    with pytest.raises(ValueError, match=r"S\.b\.yaml"):
        migrate_models(tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.yaml")} == before


def test_manifest_that_is_not_a_mapping_is_refused(tmp_path):
    folder = tmp_path / "models" / "sqlserver" / "Db"
    _write(folder / "S.a.yaml", {"id": "aw.s.a"})
    _write(folder / "model.yaml", "scalar")
    with pytest.raises(ValueError, match=r"model\.yaml"):
        migrate_models(tmp_path)


def test_migrated_old_format_model_passes_model_errors(tmp_path):
    from tools.validate import model_errors
    folder = tmp_path / "models" / "sqlserver" / "AW"
    _write(folder / "Sales.Customer.yaml", {
        "id": "aw.sales.customer",
        "kind": "table",
        "logical": {"name": "Customer"},
        "description": "A buyer.",
        "physical": {"service": "local-sqlserver", "database": "AW", "schema": "Sales", "name": "Customer"},
        "owner": "sales-team",
        "attributes": [{
            "id": "aw.sales.customer.customer_id",
            "logical": {"name": "CustomerID"},
            "description": "",
            "physical": {"name": "CustomerID", "type": "int", "nullable": False},
            "classification": "unclassified",
        }],
        "keys": {"primary": ["CustomerID"], "unique": []},
        "indexes": [],
        "relationships": [],
    })
    _write(folder / "model.yaml", {"platform": "sqlserver", "subject_areas": {"Sales": ["aw.sales.customer"]}})
    migrate_models(tmp_path)
    found = {p.relative_to(tmp_path).as_posix(): p.read_text(encoding="utf-8")
             for p in (tmp_path / "models").rglob("*.yaml")}
    assert model_errors(found) == []
