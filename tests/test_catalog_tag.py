import json

import pytest

from tools import catalog_tag
from tools.catalog_tag import tag
from tools.classification import load_patterns

PATTERNS = load_patterns()


def c(column, table="Person", schema="Person"):
    return {"service": "local-sqlserver", "database": "AdventureWorks2019", "schema": schema,
            "table": table, "column": column, "type": "int", "nullable": False, "description": ""}


EXPORT = {"exported_at": "2026-12-28",
          "columns": [c("FirstName"), c("LastName"), c("ShiftID", "Shift", "HumanResources")]}


def override(column="FirstName", **more):
    return {**c(column), "level": "Internal", "category": None, "reason": "a stage name", **more}


def test_override_beats_pattern_beats_default():
    out = tag(EXPORT, [override(column="FirstName")], PATTERNS)
    assert {x["column"]: (x["level"], x["category"], x["decided_by"]) for x in out["columns"]} == {
        "FirstName": ("Internal", None, "override"),
        "LastName": ("Confidential", "Identity", "pattern"),
        "ShiftID": ("Internal", None, "default")}
    assert [x["column"] for x in out["columns"]] == ["ShiftID", "FirstName", "LastName"]  # sorted by key


def test_override_for_a_column_not_in_the_export_fails():
    with pytest.raises(ValueError, match="Gone"):
        tag(EXPORT, [override(column="Gone")], PATTERNS)


@pytest.mark.parametrize("bad", [{"level": "Secret"}, {"category": "Nope"}, {"reason": ""}])
def test_override_with_unknown_level_or_no_reason_fails(bad):
    with pytest.raises(ValueError):
        tag(EXPORT, [override(**bad)], PATTERNS)


def test_main_writes_columns_and_stops_on_a_bad_override(tmp_path, monkeypatch):
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    (tmp_path / "catalog").mkdir()
    (tmp_path / "catalog/export.json").write_text(json.dumps(EXPORT))
    assert catalog_tag.main() == 0
    assert json.loads((tmp_path / "catalog/columns.json").read_text())["columns"][1]["decided_by"] == "pattern"
    (tmp_path / "catalog/columns.json").unlink()
    (tmp_path / "catalog/overrides.yaml").write_text(json.dumps([override(column="Gone")]))
    assert catalog_tag.main() == 1
    assert not (tmp_path / "catalog/columns.json").exists()


def test_two_overrides_for_one_column_fail():
    with pytest.raises(ValueError, match="FirstName"):
        tag(EXPORT, [override(column="FirstName"), override(column="FirstName", level="Public")], PATTERNS)


def test_a_missing_override_is_named_in_full_and_bad_yaml_is_a_message(tmp_path, monkeypatch, capsys):
    with pytest.raises(ValueError, match=r"Person\.Person\.Gone"):
        tag(EXPORT, [override(column="Gone")], PATTERNS)
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    (tmp_path / "catalog").mkdir()
    (tmp_path / "catalog/export.json").write_text(json.dumps(EXPORT))
    (tmp_path / "catalog/overrides.yaml").write_text("a: [unclosed")
    assert catalog_tag.main() == 1
    assert "Not tagged" in capsys.readouterr().out
