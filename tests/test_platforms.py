import shutil
from pathlib import Path

import pytest

from tools.platforms import load_platforms, main, resolve

FIXTURES = Path(__file__).parent / "fixtures" / "platforms"


@pytest.fixture
def platforms():
    return load_platforms(FIXTURES)


def test_load_platforms_reads_every_folder(platforms):
    assert set(platforms) == {"acme-one", "acme-two", "docdb"}
    assert platforms["docdb"].namespace == []
    assert platforms["docdb"].file_stem == "{name}"


def test_a_folder_whose_name_differs_from_its_id_is_rejected(tmp_path):
    copy = tmp_path / "platforms"
    shutil.copytree(FIXTURES, copy)
    (copy / "acme-one").rename(copy / "acme-uno")
    with pytest.raises(ValueError, match="acme-uno"):
        load_platforms(copy)


def test_resolve_returns_every_platform_for_a_shared_alias(platforms):
    assert resolve("add data to Acme", platforms) == ["acme-one", "acme-two"]


def test_resolve_prefers_the_exclusive_alias(platforms):
    assert resolve("acme one tables", platforms) == ["acme-one"]


def test_resolve_is_case_insensitive_and_whole_word(platforms):
    assert resolve("ACMEWARE", platforms) == []


def test_resolve_unknown_or_empty_is_empty(platforms):
    assert resolve("", platforms) == []
    assert resolve("oracle", platforms) == []


def test_cli_resolve_prints_json(capsys):
    assert main(["resolve", "add data to Acme"], directory=FIXTURES) == 0
    assert capsys.readouterr().out.strip() == '{"matches": ["acme-one", "acme-two"]}'


def test_cli_list_prints_every_id(capsys):
    assert main(["list"], directory=FIXTURES) == 0
    assert capsys.readouterr().out.strip() == '{"matches": ["acme-one", "acme-two", "docdb"]}'


def test_cli_guidance_prints_the_text(capsys):
    assert main(["guidance", "docdb"], directory=FIXTURES) == 0
    assert capsys.readouterr().out == "DocDB guidance.\n"


def test_a_missing_registry_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_platforms(tmp_path / "nowhere")


def test_the_real_registry_has_sql_server():
    sqlserver = load_platforms()["sqlserver"]
    assert sqlserver.name == "SQL Server"
    assert sqlserver.aliases == ("sql server", "sqlserver", "mssql", "tsql")
    assert sqlserver.namespace == ["schema"]
    assert sqlserver.file_stem == "{schema}.{name}"
    assert "subject_area" not in sqlserver.schema["properties"]
    assert "platform" not in sqlserver.schema["properties"]["physical"]["properties"]


def test_namespace_is_a_list():
    assert load_platforms()["sqlserver"].namespace == ["schema"]


def test_namespace_defaults_to_empty(platforms):
    assert platforms["docdb"].namespace == []


def test_scalar_namespace_is_rejected(tmp_path):
    copy = tmp_path / "platforms"
    shutil.copytree(FIXTURES, copy)
    (copy / "acme-one" / "platform.yaml").write_text(
        "id: acme-one\nname: Acme One\nnamespace: schema\n", encoding="utf-8")
    with pytest.raises(ValueError, match="namespace"):
        load_platforms(copy)
