import yaml

from tools.layout import (file_stem, is_manifest, load_manifests, load_models, model_dir,
                          platform_of, table_files)
from tools.platforms import Platform


def _platform(stem="{schema}.{name}"):
    return Platform(id="sqlserver", name="SQL Server", aliases=(), namespace=None,
                    file_stem=stem, schema={}, guidance="")


def test_platform_of_reads_the_second_path_segment():
    assert platform_of("models/sqlserver/AW/Sales.Address.yaml") == "sqlserver"
    assert platform_of("models/AW.yaml") is None
    assert platform_of("models/sqlserver/Sales.Address.yaml") is None
    assert platform_of("models/sqlserver/AW/deeper/x.yaml") is None
    assert platform_of("docs/sqlserver/AW/x.yaml") is None


def test_model_dir():
    assert model_dir("models/sqlserver/AW/Sales.Address.yaml") == "models/sqlserver/AW"
    assert model_dir("models/AW.yaml") is None


def test_is_manifest():
    assert is_manifest("models/sqlserver/AW/model.yaml")
    assert not is_manifest("models/sqlserver/AW/Address.yaml")
    assert not is_manifest("models/model.yaml")


def test_load_models_and_table_files_skip_the_manifest():
    files = {
        "models/sqlserver/AW/model.yaml": "platform: sqlserver\nsubject_areas: {}\n",
        "models/sqlserver/AW/Sales.Address.yaml": "id: a\nkind: table\n",
    }
    assert set(table_files(files)) == {"models/sqlserver/AW/Sales.Address.yaml"}
    assert load_models(files) == {"models/sqlserver/AW/Sales.Address.yaml": {"id": "a", "kind": "table"}}


def test_load_manifests_is_keyed_by_model_dir():
    manifest = {"platform": "sqlserver", "subject_areas": {"Sales": ["a"]}}
    files = {"models/sqlserver/AW/model.yaml": yaml.safe_dump(manifest),
             "models/sqlserver/AW/Sales.Address.yaml": "id: a\n"}
    assert load_manifests(files) == {"models/sqlserver/AW": manifest}


def test_file_stem_formats_from_the_physical_block():
    model = {"physical": {"schema": "Sales", "name": "Address"}}
    assert file_stem(_platform(), model) == "Sales.Address"
    assert file_stem(_platform("{name}"), model) == "Address"
