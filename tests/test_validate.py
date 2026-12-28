import copy

import pytest
import yaml

from tools.platforms import Platform, load_platforms
from tools.validate import model_errors

FOLDER = "models/sqlserver/AW"
MANIFEST = f"{FOLDER}/model.yaml"


def attribute(name="CustomerID"):
    return {
        "id": f"sqlserver.aw.sales.customer.{name.lower()}",
        "logical": {"name": name},
        "description": "",
        "physical": {"name": name, "type": "int", "nullable": False},
        "classification": "unclassified",
    }


TABLE = {
    "id": "sqlserver.aw.sales.customer",
    "kind": "table",
    "logical": {"name": "Customer"},
    "description": "A buyer.",
    "physical": {"service": "local-sqlserver", "database": "AW", "schema": "Sales", "name": "Customer"},
    "owner": "sales-team",
    "attributes": [attribute()],
    "keys": {"primary": ["CustomerID"], "unique": []},
    "indexes": [],
    "relationships": [],
}


def table(**changes):
    return {**copy.deepcopy(TABLE), **changes}


def named(model, schema, name):
    model["physical"] = {**model["physical"], "schema": schema, "name": name}
    return model


def view(depends_on):
    model = named(table(id="sqlserver.aw.sales.v_customer", kind="view", depends_on=depends_on, sql="SELECT 1"),
                  "Sales", "vCustomer")
    model["attributes"] = []
    model["keys"] = {"primary": [], "unique": []}
    return model


def path_of(model, folder=FOLDER):
    return f"{folder}/{model['physical']['schema']}.{model['physical']['name']}.yaml"


def files(*models, manifest=None, folder=FOLDER, prefix="aw"):
    found = {path_of(m, folder): yaml.safe_dump(m) for m in models}
    found[f"{folder}/model.yaml"] = yaml.safe_dump(manifest or {"platform": "sqlserver", "prefix": prefix})
    return found


def only_error(found):
    errors = model_errors(found)
    assert len(errors) == 1, errors
    return errors[0]


def test_a_valid_table_and_view_have_no_errors():
    assert model_errors(files(table(), view(["sqlserver.aw.sales.customer"]))) == []


def test_valid_model_with_manifest_passes():
    manifest = {"platform": "sqlserver", "prefix": "aw", "subject_areas": {"Sales": ["sqlserver.aw.sales.customer"]}}
    assert model_errors(files(table(), manifest=manifest)) == []


def test_same_table_name_in_two_schemas_is_two_files():
    sales = named(table(id="sqlserver.aw.sales.address", attributes=[]), "Sales", "Address")
    person = named(table(id="sqlserver.aw.person.address", attributes=[]), "Person", "Address")
    for model in (sales, person):
        model["keys"] = {"primary": [], "unique": []}
    found = files(sales, person)

    assert {f"{FOLDER}/Sales.Address.yaml", f"{FOLDER}/Person.Address.yaml"} <= set(found)
    assert model_errors(found) == []


def test_file_name_must_match_the_platform_stem():
    found = {f"{FOLDER}/Customer.yaml": yaml.safe_dump(table()), MANIFEST: "platform: sqlserver\nprefix: aw\n"}

    error = only_error(found)
    assert f"{FOLDER}/Customer.yaml" in error and "Sales.Customer.yaml" in error


def test_unknown_platform_folder_is_an_error():
    found = {"models/oracle/AW/x.yaml": yaml.safe_dump(table()),
             "models/oracle/AW/model.yaml": "platform: oracle\n"}

    assert "oracle" in only_error(found)


def test_manifest_platform_must_match_its_folder():
    error = only_error(files(table(), manifest={"platform": "postgres", "prefix": "aw"}))
    assert MANIFEST in error and "postgres" in error and "sqlserver" in error


def test_model_without_manifest_is_an_error():
    found = files(table())
    del found[MANIFEST]

    error = only_error(found)
    assert FOLDER in error and "model.yaml" in error


def test_subject_area_lists_unknown_id():
    manifest = {"platform": "sqlserver", "prefix": "aw", "subject_areas": {"Sales": ["sqlserver.aw.sales.gone"]}}
    error = only_error(files(table(), manifest=manifest))
    assert "Sales" in error and "sqlserver.aw.sales.gone" in error


def test_subject_area_lists_an_id_twice():
    manifest = {"platform": "sqlserver", "prefix": "aw",
                "subject_areas": {"Sales": ["sqlserver.aw.sales.customer", "sqlserver.aw.sales.customer"]}}
    error = only_error(files(table(), manifest=manifest))
    assert "Sales" in error and "sqlserver.aw.sales.customer" in error


def test_table_in_no_area_and_in_two_areas_are_valid():
    manifest = {"platform": "sqlserver", "prefix": "aw", "subject_areas": {
        "Sales": ["sqlserver.aw.sales.v_customer"], "Marketing": ["sqlserver.aw.sales.v_customer"]}}
    assert model_errors(files(table(), view(["sqlserver.aw.sales.customer"]), manifest=manifest)) == []


def test_physical_only_table_is_valid():
    model = table()
    del model["logical"]
    for item in model["attributes"]:
        del item["logical"]

    assert model_errors(files(model)) == []


def test_description_lives_on_the_object_and_attribute():
    old_style = table(logical={"name": "Customer", "description": "A buyer."})
    assert "description" in only_error(files(old_style))

    missing = table()
    del missing["description"]
    assert "description" in only_error(files(missing))

    attribute_missing = table()
    del attribute_missing["attributes"][0]["description"]
    assert "description" in only_error(files(attribute_missing))


def test_old_subject_area_field_on_a_table_is_rejected():
    assert "subject_area" in only_error(files(table(subject_area="Sales")))


def test_old_platform_field_on_physical_is_rejected():
    model = table()
    model["physical"]["platform"] = "sqlserver"
    assert "platform" in only_error(files(model))


def test_reference_into_another_model_is_an_error():
    other = named(table(id="sqlserver.aw2.sales.region", attributes=[]), "Sales", "Region")
    other["keys"] = {"primary": [], "unique": []}
    referring = table(relationships=[{
        "id": "sqlserver.aw.rel.customer__region", "to": "sqlserver.aw2.sales.region",
        "columns": {"CustomerID": "CustomerID"}, "cardinality": "many-to-one", "identifying": False,
    }])
    found = {**files(referring), **files(other, folder="models/sqlserver/AW2", prefix="aw2")}

    error = only_error(found)
    assert "refers to sqlserver.aw2.sales.region, which is in another model" in error


def test_unparseable_manifest_does_not_raise():
    found = files(table())
    found[MANIFEST] = "platform: ["

    assert MANIFEST in only_error(found)


@pytest.mark.parametrize("text", ["- a\n- b\n", "platform: 3\nprefix: aw\n",
                                  "platform: sqlserver\nprefix: aw\nextra: 1\n",
                                  "platform: sqlserver\nprefix: aw\nsubject_areas: {Sales: x}\n"])
def test_manifest_of_the_wrong_shape_is_an_error(text):
    found = files(table())
    found[MANIFEST] = text

    assert MANIFEST in only_error(found)


def test_unparseable_file_is_reported():
    found = files()
    found[f"{FOLDER}/bad.yaml"] = "a: ["
    assert f"{FOLDER}/bad.yaml" in only_error(found)


@pytest.mark.parametrize("missing", ["owner", "description", "attributes", "id"])
def test_missing_required_field_is_reported(missing):
    model = table()
    del model[missing]

    assert missing in only_error(files(model))


def test_misspelled_field_is_reported():
    assert "ownr" in only_error(files(table(ownr="x")))


def test_unknown_classification_is_reported():
    model = table()
    model["attributes"][0]["classification"] = "secret"

    assert "secret" in only_error(files(model))


def test_a_model_without_classification_is_valid():
    model = table()
    del model["attributes"][0]["classification"]

    assert model_errors(files(model)) == []


def test_view_without_sql_is_reported():
    model = view([])
    del model["sql"]

    assert "sql" in only_error(files(model))


def test_same_id_in_two_files_is_reported():
    other = named(table(attributes=[]), "Sales", "Client")
    other["keys"] = {"primary": [], "unique": []}

    assert "sqlserver.aw.sales.customer" in only_error(files(table(), other))


@pytest.mark.parametrize("model", [
    table(relationships=[{
        "id": "sqlserver.aw.rel.x", "to": "sqlserver.aw.sales.gone", "columns": {"CustomerID": "CustomerID"},
        "cardinality": "many-to-one", "identifying": False,
    }]),
    view(["sqlserver.aw.sales.gone"]),
], ids=["relationship", "view"])
def test_reference_to_a_missing_object_is_reported(model):
    assert "sqlserver.aw.sales.gone, which no model defines" in only_error(files(model))


@pytest.mark.parametrize("path", [f"{FOLDER}/customer.yml", "models/notes.txt"])
def test_anything_else_under_models_is_reported(path):
    assert path in only_error({**files(), path: "a: 1"})


def test_a_yaml_file_outside_a_model_folder_is_reported():
    assert "models/AW.yaml" in only_error({"models/AW.yaml": "a: 1"})


def test_document_that_is_not_a_mapping_is_reported():
    found = files()
    found[f"{FOLDER}/x.yaml"] = "/etc/passwd"
    assert f"{FOLDER}/x.yaml" in only_error(found)


def test_a_file_name_that_cannot_be_built_is_an_error_not_a_crash():
    loose = Platform(id="acme", name="Acme", aliases=(), namespace=[], file_stem="{zone}.{name}",
                     schema={"type": "object"}, guidance="")
    found = {"models/acme/M/x.yaml": yaml.safe_dump(table()).replace("sqlserver.aw.", "acme.aw."),
             "models/acme/M/model.yaml": "platform: acme\nprefix: aw\n"}

    assert "{zone}.{name}" in only_error_with(found, {"acme": loose})


def only_error_with(found, platforms):
    errors = model_errors(found, platforms)
    assert len(errors) == 1, errors
    return errors[0]


# --- ids carry the platform and the model's prefix ---

def rehomed(model, old, new):
    """The model with every id starting `old` moved to start `new`."""
    return yaml.safe_load(yaml.safe_dump(model).replace(old, new))


def test_manifest_without_prefix_is_an_error():
    error = only_error(files(table(), manifest={"platform": "sqlserver"}))
    assert MANIFEST in error and "prefix" in error


@pytest.mark.parametrize("prefix", ["AW.2019", "AW", "aw.2019", "2019aw", ""])
def test_prefix_must_be_lower_snake(prefix):
    error = only_error(files(table(), manifest={"platform": "sqlserver", "prefix": prefix}))
    assert MANIFEST in error and "prefix" in error


def test_id_must_start_with_platform_and_prefix():
    model = table(id="aw2019.sales.x")
    model["attributes"] = []
    model["keys"] = {"primary": [], "unique": []}
    errors = model_errors(files(model, prefix="aw2019"))
    assert any("id aw2019.sales.x must start with sqlserver.aw2019." in e for e in errors), errors


def test_wrong_platform_in_id_is_an_error():
    model = rehomed(table(), "sqlserver.aw.", "oracle.aw2019.")
    errors = model_errors(files(model, prefix="aw2019"))
    path = path_of(model)
    assert f"{path}: id oracle.aw2019.sales.customer must start with sqlserver.aw2019." in errors, errors
    # The SQL Server id pattern rejects the other platform's ids as well, attributes included.
    assert any("$.attributes[0].id" in e and "oracle.aw2019.sales.customer.customerid" in e
               for e in errors), errors


def test_attribute_and_relationship_ids_are_checked_too():
    model = table(relationships=[{
        "id": "sqlserver.other.rel.customer__self", "to": "sqlserver.aw.sales.customer",
        "columns": {"CustomerID": "CustomerID"}, "cardinality": "many-to-one", "identifying": False,
    }])
    model["attributes"][0]["id"] = "sqlserver.other.sales.customer.customerid"
    errors = model_errors(files(model))
    path = path_of(model)
    assert sorted(errors) == sorted([
        f"{path}: id sqlserver.other.sales.customer.customerid must start with sqlserver.aw.",
        f"{path}: id sqlserver.other.rel.customer__self must start with sqlserver.aw.",
    ])


def test_valid_ids_with_the_declared_prefix_pass():
    model = rehomed(table(), "sqlserver.aw.", "sqlserver.aw2019.")
    assert model_errors(files(model, prefix="aw2019")) == []


def test_two_models_cannot_share_a_prefix_on_one_platform():
    other = named(table(id="sqlserver.aw.sales.region", attributes=[]), "Sales", "Region")
    other["keys"] = {"primary": [], "unique": []}
    found = {**files(table()), **files(other, folder="models/sqlserver/AW2")}

    error = only_error(found)
    assert error == (f"models/sqlserver/AW2/model.yaml: prefix aw is already used by {MANIFEST} "
                     "on sqlserver")


def test_prefix_that_is_the_start_of_another_does_not_collide():
    other = rehomed(table(), "sqlserver.aw.", "sqlserver.aw2019.")
    found = {**files(table()), **files(other, folder="models/sqlserver/AW2019", prefix="aw2019")}
    assert model_errors(found) == []


def test_aw_model_does_not_accept_aw2019_ids_and_vice_versa():
    in_aw = rehomed(table(), "sqlserver.aw.", "sqlserver.aw2019.")
    in_aw2019 = named(table(id="sqlserver.aw.sales.region", attributes=[]), "Sales", "Region")
    in_aw2019["keys"] = {"primary": [], "unique": []}
    found = {**files(in_aw), **files(in_aw2019, folder="models/sqlserver/AW2019", prefix="aw2019")}

    errors = model_errors(found)
    assert f"{path_of(in_aw)}: id sqlserver.aw2019.sales.customer must start with sqlserver.aw." in errors
    assert ("models/sqlserver/AW2019/Sales.Region.yaml: id sqlserver.aw.sales.region "
            "must start with sqlserver.aw2019.") in errors


def test_same_prefix_on_different_platforms_is_allowed():
    sqlserver = load_platforms()["sqlserver"]
    schema = copy.deepcopy(sqlserver.schema)
    schema["$defs"]["id"]["pattern"] = "^[a-z0-9_]+(\\.[a-z0-9_]+)+$"
    postgres = Platform(id="postgres", name="PostgreSQL", aliases=(), namespace=sqlserver.namespace,
                        file_stem=sqlserver.file_stem, schema=schema, guidance="")
    in_postgres = rehomed(table(), "sqlserver.aw.", "postgres.aw.")
    found = {**files(table()),
             **files(in_postgres, folder="models/postgres/AW",
                     manifest={"platform": "postgres", "prefix": "aw"})}

    assert model_errors(found, {"sqlserver": sqlserver, "postgres": postgres}) == []


def test_model_with_an_invalid_manifest_skips_the_prefix_check():
    found = files(table())
    found[MANIFEST] = "platform: sqlserver\nprefix: Bad.Prefix\n"

    assert MANIFEST in only_error(found)


@pytest.mark.parametrize("identifier", ["sqlserver.aw.customer", "aw.sales.customer"])
def test_sqlserver_id_pattern_needs_platform_prefix_schema_and_object(identifier):
    model = table(id=identifier)
    model["attributes"] = []
    model["keys"] = {"primary": [], "unique": []}
    errors = model_errors(files(model))
    assert any("$.id" in e and "does not match" in e for e in errors), errors


def test_the_sample_models_tree_has_no_errors():
    from pathlib import Path
    root = Path(__file__).parent / "fixtures"
    found = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
             for p in (root / "models").rglob("*.yaml")}
    assert found
    assert model_errors(found) == []
