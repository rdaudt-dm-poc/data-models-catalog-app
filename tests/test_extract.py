import datetime

import pytest
import yaml

from tools.extract.build import (
    build_lineage, build_manifests, build_models, dump_yaml, logical_name, snake, type_text,
)
from tools.validate import model_errors


@pytest.mark.parametrize("name, expected", [
    ("BusinessEntityID", "business_entity_id"),
    ("vSalesPerson", "v_sales_person"),
    ("AWBuildVersion", "aw_build_version"),
    ("Database Version", "database_version"),
    ("AddressLine1", "address_line1"),
])
def test_snake(name, expected):
    assert snake(name) == expected


def test_logical_name_expands_id():
    assert logical_name("BusinessEntityID") == "Business Entity Identifier"


@pytest.mark.parametrize("column, expected", [
    (("nvarchar", 100, 0, 0), "nvarchar(50)"),
    (("varchar", -1, 0, 0), "varchar(max)"),
    (("decimal", 9, 19, 4), "decimal(19,4)"),
    (("int", 4, 10, 0), "int"),
])
def test_type_text(column, expected):
    assert type_text(*column) == expected


def column(name, **more):
    return {"name": name, "type": "int", "max_length": 4, "precision": 10, "scale": 0,
            "nullable": False, "description": None, **more}


def obj(name, columns, kind="table", **more):
    return {"schema": "Sales", "name": name, "kind": kind, "description": None, "sql": None,
            "columns": [column(c) for c in columns], "primary_key": [], "unique": [],
            "indexes": [], "foreign_keys": [], **more}


def fk(name, columns):
    return {"name": name, "to": ("Sales", "Address"), "columns": columns}


CATALOG = {
    "database": "AdventureWorks2019",
    "objects": [
        obj("Address", ["AddressID"], primary_key=["AddressID"], description="Street data."),
        obj("SalesOrderHeader", ["SalesOrderID", "BillToAddressID", "ShipToAddressID"],
            primary_key=["SalesOrderID"],
            foreign_keys=[fk("a", {"BillToAddressID": "AddressID"}),
                          fk("b", {"ShipToAddressID": "AddressID"})]),
        obj("AddressNote", ["AddressID"], primary_key=["AddressID"],
            foreign_keys=[fk("c", {"AddressID": "AddressID"})]),
        obj("vOrders", ["SalesOrderID"], kind="view",
            sql="CREATE VIEW Sales.vOrders AS  \r\nSELECT SalesOrderID \r\nFROM Sales.SalesOrderHeader\r\n"),
    ],
    "dependencies": [
        ("Sales", "vOrders", "Sales", "SalesOrderHeader"),
        ("Sales", "vOrders", "Sales", "SalesOrderHeader"),
        ("Sales", "vOrders", "dbo", "ufnNotAModel"),
    ],
}


@pytest.fixture
def models():
    return build_models(CATALOG, {"AdventureWorks2019.Sales.SalesOrderHeader": "Sales Order"})


def model(models, name):
    return models[f"models/sqlserver/AdventureWorks2019/Sales.{name}.yaml"]


def test_built_models_pass_the_validator(models):
    files = {path: dump_yaml(m) for path, m in {**models, **build_manifests(CATALOG, models)}.items()}

    assert model_errors(files) == []


def test_table_identity_names_and_placeholders(models):
    order = model(models, "SalesOrderHeader")

    assert order["id"] == "sqlserver.aw2019.sales.sales_order_header"
    assert order["logical"]["name"] == "Sales Order"
    assert order["physical"]["service"] == "local-sqlserver"
    assert order["owner"] == "sales-team"
    assert order["attributes"][0]["id"] == "sqlserver.aw2019.sales.sales_order_header.sales_order_id"
    assert all("classification" not in a for a in order["attributes"])
    assert model(models, "Address")["description"] == "Street data."
    assert order["logical"] == {"name": "Sales Order"}
    assert order["attributes"][0]["logical"] == {"name": "Sales Order Identifier"}
    assert "description" in order["attributes"][0]
    assert "subject_area" not in order
    assert "platform" not in order["physical"]


def test_manifest_groups_sorted_ids_by_subject_area(models):
    manifests = build_manifests(CATALOG, models)

    assert manifests == {"models/sqlserver/AdventureWorks2019/model.yaml": {
        "platform": "sqlserver",
        "prefix": "aw2019",
        "subject_areas": {"Sales": [
            "sqlserver.aw2019.sales.address", "sqlserver.aw2019.sales.address_note",
            "sqlserver.aw2019.sales.sales_order_header", "sqlserver.aw2019.sales.v_orders"]},
    }}


def test_warehouse_manifest_uses_warehouse_area():
    catalog = {"database": "AdventureWorksDW2019", "dependencies": [],
               "objects": [{**obj("DimDate", ["DateKey"]), "schema": "dbo"}]}
    manifests = build_manifests(catalog, build_models(catalog, {}))

    assert manifests["models/sqlserver/AdventureWorksDW2019/model.yaml"]["subject_areas"] == {
        "Warehouse": ["sqlserver.awdw2019.dbo.dim_date"]}


def test_same_table_name_in_two_schemas_gives_two_files():
    catalog = {"database": "AdventureWorks2019", "dependencies": [],
               "objects": [obj("Thing", ["ThingID"]), {**obj("Thing", ["ThingID"]), "schema": "Other"}]}

    assert sorted(build_models(catalog, {})) == [
        "models/sqlserver/AdventureWorks2019/Other.Thing.yaml",
        "models/sqlserver/AdventureWorks2019/Sales.Thing.yaml"]


def test_two_foreign_keys_to_one_table_get_distinct_ids(models):
    ids = [r["id"] for r in model(models, "SalesOrderHeader")["relationships"]]

    assert ids == [
        "sqlserver.aw2019.rel.sales_order_header__address__bill_to_address_id",
        "sqlserver.aw2019.rel.sales_order_header__address__ship_to_address_id",
    ]


def test_cardinality_and_identifying_follow_the_keys(models):
    note = model(models, "AddressNote")["relationships"][0]
    order = model(models, "SalesOrderHeader")["relationships"][0]

    assert (note["cardinality"], note["identifying"]) == ("one-to-one", True)
    assert (order["cardinality"], order["identifying"]) == ("many-to-one", False)


def test_view_depends_only_on_modelled_objects_and_keeps_readable_sql(models):
    view = model(models, "vOrders")

    assert view["depends_on"] == ["sqlserver.aw2019.sales.sales_order_header"]
    assert view["sql"].startswith("CREATE VIEW Sales.vOrders AS\nSELECT SalesOrderID\n")
    assert "sql: |" in dump_yaml(view)
    assert yaml.safe_load(dump_yaml(view)) == view


SYNTHETIC = {
    "edges": [{"from": "sqlserver.aw2019.sales.sales_order_header",
               "to": "sqlserver.aw2019.sales.address", "via": "etl"}],
    "consumers": [{"name": "Report", "reads": "sqlserver.aw2019.sales.address",
                   "select_star": True, "tolerance": "strict", "owner": "bi"}],
}


def test_lineage_marks_what_is_real_and_what_is_synthetic():
    lineage = build_lineage([CATALOG], SYNTHETIC, datetime.date(2026, 11, 29))

    assert lineage["generated_at"] == "2026-11-29"
    assert lineage["edges"][0] == {
        "from": "sqlserver.aw2019.sales.sales_order_header",
        "to": "sqlserver.aw2019.sales.v_orders",
        "source": "sys.sql_expression_dependencies", "synthetic": False,
    }
    assert len(lineage["edges"]) == 2
    assert lineage["edges"][1]["synthetic"] is True
    assert lineage["consumers"][0]["synthetic"] is True


def test_lineage_naming_an_unknown_object_is_refused():
    wrong = {"edges": [], "consumers": [{"name": "R", "reads": "sqlserver.aw2019.sales.nope"}]}

    with pytest.raises(ValueError, match="nope"):
        build_lineage([CATALOG], wrong, datetime.date(2026, 11, 29))


def test_lineage_naming_an_unknown_column_is_refused():
    wrong = {"consumers": [], "edges": [{
        "from": "sqlserver.aw2019.sales.sales_order_header",
        "to": "sqlserver.aw2019.sales.address",
        "columns": [["BillToAddressID", "NoSuchColumn"]],
    }]}

    with pytest.raises(ValueError, match="NoSuchColumn"):
        build_lineage([CATALOG], wrong, datetime.date(2026, 11, 29))


def test_databases_file_declares_the_prefixes(tmp_path):
    from tools.extract.build import load_prefixes
    path = tmp_path / "databases.yaml"
    path.write_text("Sales2020: s20\nHrDw: hr_dw\n", encoding="utf-8")
    assert load_prefixes(path) == {"Sales2020": "s20", "HrDw": "hr_dw"}


def test_shipped_databases_file_has_the_sample_databases():
    from tools.extract.build import PREFIXES
    assert PREFIXES == {"AdventureWorks2019": "aw2019", "AdventureWorksDW2019": "awdw2019"}


@pytest.mark.parametrize("text, message", [
    ("Db: AW2019\n", "Db"),            # not lower snake_case
    ("Db: a.b\n", "Db"),               # dotted
    ("Db: ''\n", "Db"),                # empty
    ("A: same\nB: same\n", "same"),    # two databases, one prefix
    ("- Db\n", "databases.yaml"),      # not a mapping
    ("", "databases.yaml"),            # nothing declared
])
def test_databases_file_with_a_bad_entry_is_refused(tmp_path, text, message):
    from tools.extract.build import load_prefixes
    path = tmp_path / "databases.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_prefixes(path)


# --- subject areas from tools/extract/subject_areas.yaml -------------------------------

from tools.extract.build import leaving_areas, load_subject_areas  # noqa: E402

AREAS = {
    "areas": {"Orders": ["Sales.SalesOrderHeader", "Sales.vOrders"], "Addresses": ["Sales.Address"]},
    "shared": {"Orders": ["Sales.Address"]},
}


def area_ids(areas, catalog=CATALOG):
    models = build_models(catalog, {})
    manifest = build_manifests(catalog, models, areas)
    return next(iter(manifest.values()))["subject_areas"]


def test_manifest_uses_configured_subject_areas():
    assert area_ids(AREAS)["Orders"] == [
        "sqlserver.aw2019.sales.address", "sqlserver.aw2019.sales.sales_order_header",
        "sqlserver.aw2019.sales.v_orders"]
    assert area_ids(AREAS)["Addresses"] == ["sqlserver.aw2019.sales.address"]


def test_object_missing_from_the_areas_file_gets_a_default_area_not_dropped():
    listed = {a for ids in area_ids(AREAS).values() for a in ids}
    # AddressNote is in the catalog but in neither "areas" nor "shared"
    assert "sqlserver.aw2019.sales.address_note" in listed
    assert "sqlserver.aw2019.sales.address_note" in area_ids(AREAS)["Sales"]


def test_areas_file_naming_an_unknown_object_is_refused():
    wrong = {"areas": {"Orders": ["Sales.NoSuchTable"]}, "shared": {}}

    with pytest.raises(ValueError, match="Sales.NoSuchTable"):
        area_ids(wrong)


def test_shared_objects_appear_in_their_extra_areas_and_keep_one_home():
    areas = area_ids(AREAS)
    home = [name for name, ids in AREAS["areas"].items() if "Sales.Address" in ids]

    assert home == ["Addresses"]
    assert "sqlserver.aw2019.sales.address" in areas["Orders"]
    assert "sqlserver.aw2019.sales.address" in areas["Addresses"]


def test_load_subject_areas_refuses_an_object_with_two_home_areas(tmp_path):
    path = tmp_path / "areas.yaml"
    path.write_text("AdventureWorks2019:\n  areas:\n    A: [Sales.X]\n    B: [Sales.X]\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Sales.X"):
        load_subject_areas(path)


def test_load_subject_areas_refuses_sharing_an_object_that_has_no_home(tmp_path):
    path = tmp_path / "areas.yaml"
    path.write_text("AdventureWorks2019:\n  areas:\n    A: [Sales.X]\n  shared:\n    A: [Sales.Y]\n",
                    encoding="utf-8")

    with pytest.raises(ValueError, match="Sales.Y"):
        load_subject_areas(path)


def test_committed_subject_areas_are_well_formed():
    declared = load_subject_areas()
    aw = declared["AdventureWorks2019"]
    homes = [name for names in aw["areas"].values() for name in names]

    assert len(homes) == len(set(homes)) == 91
    assert len(aw["areas"]) == 13
    assert set(declared) == {"AdventureWorks2019", "AdventureWorksDW2019"}


def test_check_reports_foreign_keys_that_leave_their_area(models):
    separate = {"areas": {"Orders": ["Sales.SalesOrderHeader"],
                          "Addresses": ["Sales.Address", "Sales.AddressNote"]}, "shared": {}}
    shared = {**separate, "shared": {"Orders": ["Sales.Address"]}}

    def leaving(areas):
        manifest = next(iter(build_manifests(CATALOG, models, areas).values()))
        return leaving_areas(models, manifest)

    assert leaving(separate) == [
        ("sqlserver.aw2019.sales.sales_order_header", "sqlserver.aw2019.sales.address")] * 2
    assert leaving(shared) == []
