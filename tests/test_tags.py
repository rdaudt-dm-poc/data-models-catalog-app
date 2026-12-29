import json

from tools import tags
from tools.catalog import Catalog
from tools.erd_data import build_diagram
from tools.erd_scope import Scope
from tools.model_show import render

SHIFT = "sqlserver.aw2019.human_resources.shift"
WHOLE = Scope(model="models/sqlserver/M", whole_model=True)


def entry(column, level="Internal", category=None):
    return {"service": "local-sqlserver", "database": "AdventureWorks2019", "schema": "HumanResources",
            "table": "Shift", "column": column, "level": level, "category": category, "decided_by": "pattern"}


def table(*columns):
    return {"id": SHIFT, "kind": "table", "description": "x", "owner": "t",
            "physical": {"service": "local-sqlserver", "database": "AdventureWorks2019",
                         "schema": "HumanResources", "name": "Shift"},
            "attributes": [{"id": f"{SHIFT}.{c.lower()}", "description": "x",
                            "physical": {"name": c, "type": "int", "nullable": False}} for c in columns]}


CATALOG = Catalog("2026-12-28", [entry("Name", "Confidential", "Identity"), entry("ShiftID")])


def test_a_catalogued_column_has_a_tag_and_an_unlisted_one_is_not_catalogued_not_safe():
    model = table("Name", "ShiftID", "Fresh")
    found = [tags.column_tag(CATALOG, model, a) for a in model["attributes"]]
    assert found[0] == {"level": "Confidential", "category": "Identity", "by": "pattern"}
    assert found[1]["level"] == "Internal" and found[2] is None
    assert [tags.text(t) for t in found] == ["Confidential, Identity", "Internal", "not catalogued"]
    assert tags.highest(found) == "Confidential" and tags.highest([None]) is None


def test_names_match_case_insensitively_and_no_catalog_means_no_tag():
    model = table("NAME")
    assert tags.column_tag(CATALOG, model, model["attributes"][0])["level"] == "Confidential"
    assert tags.column_tag(None, model, model["attributes"][0]) is None


def test_load_optional_is_none_without_a_readable_catalog(tmp_path):
    assert tags.load_optional(tmp_path) is None
    (tmp_path / "catalog").mkdir()
    (tmp_path / "catalog" / "columns.json").write_text("nope", encoding="utf-8")
    assert tags.load_optional(tmp_path) is None
    (tmp_path / "catalog" / "columns.json").write_text(
        json.dumps({"exported_at": "d", "columns": [entry("Name")]}), encoding="utf-8")
    assert tags.load_optional(tmp_path).exported_at == "d"


def files(*columns):
    import yaml
    return {"models/sqlserver/M/HumanResources.Shift.yaml": yaml.safe_dump(table(*columns), sort_keys=False),
            "models/sqlserver/M/model.yaml": yaml.safe_dump({"platform": "sqlserver", "prefix": "aw2019",
                                                             "subject_areas": {}})}


def test_the_diagram_carries_tags_the_table_level_and_the_export_date():
    f = files("Name", "ShiftID", "Fresh")
    diagram = build_diagram(f, f, catalog=CATALOG, scope=WHOLE)
    node = diagram["models"][0]["nodes"][0]
    assert [c["tag"] and c["tag"]["level"] for c in node["columns"]] == ["Confidential", "Internal", None]
    assert node["level"] == "Confidential" and diagram["catalog"] == {"exported_at": "2026-12-28"}


def test_without_a_catalog_the_diagram_says_so_and_has_no_tags():
    f = files("Name")
    diagram = build_diagram(f, f, scope=WHOLE)
    assert diagram["catalog"] is None
    assert diagram["models"][0]["nodes"][0]["columns"][0]["tag"] is None
    assert diagram["models"][0]["nodes"][0]["level"] is None


def test_model_show_prints_the_classification_of_each_column():
    text = render(files("Name", "Fresh"), ["shift"], catalog=CATALOG)
    assert "Name int not null [Confidential, Identity]" in text and "Fresh int not null [not catalogued]" in text
    assert "[" not in render(files("Name"), ["shift"]).split("Name int")[1].split(":")[0]
