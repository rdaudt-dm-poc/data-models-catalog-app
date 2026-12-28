import json

import pytest

from tools import catalog_export
from tools.catalog_export import export
from tools.extract.catalog import ExtractError


def col(name, type_="nvarchar", max_length=100, description=None):
    return {"name": name, "type": type_, "max_length": max_length, "precision": 0, "scale": 0,
            "nullable": False, "description": description}


def read(database="AdventureWorks2019", columns=()):
    return {"database": database, "dependencies": [],
            "objects": [{"schema": "Person", "name": "Person", "kind": "table", "columns": list(columns)}]}


def test_export_has_one_entry_per_column_with_full_type():
    out = export([read(columns=[col("LastName"), col("Name.First", max_length=60)])], "2026-12-28")
    assert [(c["column"], c["type"]) for c in out["columns"]] == [
        ("LastName", "nvarchar(50)"), ("Name.First", "nvarchar(30)")]
    assert {c["service"] for c in out["columns"]} == {"local-sqlserver"}
    assert out["exported_at"] == "2026-12-28"
    assert all(c["description"] == "" and "level" not in c for c in out["columns"])


def test_export_of_a_database_with_no_tables_is_an_error():
    with pytest.raises(ValueError, match="AdventureWorksDW2019"):
        export([{"database": "AdventureWorksDW2019", "objects": [], "dependencies": []}], "2026-12-28")


def test_failed_read_writes_nothing(tmp_path, monkeypatch):
    calls = []

    def fake_read(server, database):
        calls.append(database)
        if len(calls) == 2:
            raise ExtractError("cannot read")
        return read(database, [col("A")])

    monkeypatch.setattr(catalog_export.source, "read", fake_read)
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    assert catalog_export.main(["srv"]) == 1
    assert not (tmp_path / "catalog").exists()


def test_main_writes_the_export(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog_export.source, "read", lambda s, d: read(d, [col("A")]))
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    assert catalog_export.main(["srv"]) == 0
    assert len(json.loads((tmp_path / "catalog/export.json").read_text())["columns"]) == 2
