import sys
from pathlib import Path

import pytest

from tools.extract import __main__ as cli
from tools.extract import catalog
from tools.extract.catalog import ExtractError


def table(schema, name, **more):
    return {"schema": schema, "name": name, "kind": "table", "description": "A table.", "sql": None,
            "columns": [{"name": f"{name}ID", "type": "int", "max_length": 4, "precision": 10, "scale": 0,
                         "nullable": False, "description": "Key."}],
            "primary_key": [f"{name}ID"], "unique": [], "indexes": [], "foreign_keys": [], **more}


FAKE = {
    "AdventureWorks2019": {"database": "AdventureWorks2019", "objects": [table("Sales", "Address")], "dependencies": []},
    "AdventureWorksDW2019": {"database": "AdventureWorksDW2019", "objects": [table("dbo", "DimDate")], "dependencies": []},
}


@pytest.fixture
def places(tmp_path, monkeypatch):
    """A models repository and an app root that start with one old file each."""
    models, app = tmp_path / "models-repo", tmp_path / "app"
    old = models / "models" / "sqlserver" / "AdventureWorks2019" / "Old.yaml"
    old.parent.mkdir(parents=True)
    old.write_text("old: true\n", encoding="utf-8")
    (app / "lineage").mkdir(parents=True)
    (app / "lineage" / "lineage.json").write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("DMC_MODELS_ROOT", str(models))
    monkeypatch.setattr(cli, "APP_ROOT", app)
    monkeypatch.setattr(cli, "load_subject_areas", lambda: {})
    monkeypatch.setattr(cli.catalog, "read", lambda server, database: FAKE[database])
    # the real synthetic lineage names real AdventureWorks objects that the fake catalog lacks
    monkeypatch.setattr(cli, "build_lineage",
                        lambda catalogs, synthetic, today: {"generated_at": "t", "edges": [], "consumers": []})
    return models, app, old


def tree(root: Path) -> dict:
    return {str(p.relative_to(root)): p.read_text(encoding="utf-8") for p in sorted(root.rglob("*")) if p.is_file()}


def test_nothing_is_written_when_the_second_database_fails(places, monkeypatch, capsys):
    models, app, old = places

    def read(server, database):
        if database == "AdventureWorksDW2019":
            raise ExtractError("cannot read AdventureWorksDW2019 on localhost: no such database")
        return FAKE[database]

    monkeypatch.setattr(cli.catalog, "read", read)
    before = (tree(models), tree(app))

    assert cli.main([]) == 1
    assert (tree(models), tree(app)) == before
    assert old.exists()
    assert "no such database" in capsys.readouterr().err


def test_out_writes_only_under_the_given_directory(places, tmp_path):
    models, app, old = places
    out = tmp_path / "scratch"
    before = (tree(models), tree(app))

    assert cli.main(["--out", str(out)]) == 0
    assert (tree(models), tree(app)) == before
    assert (out / "models" / "sqlserver" / "AdventureWorks2019" / "Sales.Address.yaml").exists()
    assert (out / "models" / "sqlserver" / "AdventureWorksDW2019" / "model.yaml").exists()
    assert (out / "lineage" / "lineage.json").exists()


def test_check_writes_nothing_and_reports_changed_files(places, capsys):
    models, app, old = places
    before = (tree(models), tree(app))

    assert cli.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert (tree(models), tree(app)) == before
    assert "would add 4" in out and "would remove 1" in out
    assert "Old.yaml" in out
    assert "foreign keys leaving their subject area: 0" in out


def test_out_and_check_cannot_be_combined(places):
    with pytest.raises(SystemExit):
        cli.main(["--check", "--out", "x"])


def test_missing_pyodbc_message_names_the_requirement(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyodbc", None)
    with pytest.raises(ExtractError) as raised:
        catalog.read("localhost", "AdventureWorks2019")

    message = str(raised.value)
    assert "Windows login" in message and "ODBC Driver 17" in message
    assert "requirements-extract.txt" in message and "reload-demo" in message
