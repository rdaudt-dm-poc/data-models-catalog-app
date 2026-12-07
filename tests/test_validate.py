import copy

import pytest
import yaml

from tools.platforms import Platform
from tools.validate import model_errors

FOLDER = "models/sqlserver/AW"
MANIFEST = f"{FOLDER}/model.yaml"


def attribute(name="CustomerID"):
    return {
        "id": f"aw.sales.customer.{name.lower()}",
        "logical": {"name": name},
        "description": "",
        "physical": {"name": name, "type": "int", "nullable": False},
        "classification": "unclassified",
    }


TABLE = {
    "id": "aw.sales.customer",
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
    model = named(table(id="aw.sales.v_customer", kind="view", depends_on=depends_on, sql="SELECT 1"),
                  "Sales", "vCustomer")
    model["attributes"] = []
    model["keys"] = {"primary": [], "unique": []}
    return model


def path_of(model, folder=FOLDER):
    return f"{folder}/{model['physical']['schema']}.{model['physical']['name']}.yaml"


def files(*models, manifest=None, folder=FOLDER):
    found = {path_of(m, folder): yaml.safe_dump(m) for m in models}
    found[f"{folder}/model.yaml"] = yaml.safe_dump(manifest or {"platform": "sqlserver"})
    return found


def only_error(found):
    errors = model_errors(found)
    assert len(errors) == 1, errors
    return errors[0]


def test_a_valid_table_and_view_have_no_errors():
    assert model_errors(files(table(), view(["aw.sales.customer"]))) == []


def test_valid_model_with_manifest_passes():
    manifest = {"platform": "sqlserver", "subject_areas": {"Sales": ["aw.sales.customer"]}}
    assert model_errors(files(table(), manifest=manifest)) == []


def test_same_table_name_in_two_schemas_is_two_files():
    sales = named(table(id="aw.sales.address", attributes=[]), "Sales", "Address")
    person = named(table(id="aw.person.address", attributes=[]), "Person", "Address")
    for model in (sales, person):
        model["keys"] = {"primary": [], "unique": []}
    found = files(sales, person)

    assert {f"{FOLDER}/Sales.Address.yaml", f"{FOLDER}/Person.Address.yaml"} <= set(found)
    assert model_errors(found) == []


def test_file_name_must_match_the_platform_stem():
    found = {f"{FOLDER}/Customer.yaml": yaml.safe_dump(table()), MANIFEST: "platform: sqlserver\n"}

    error = only_error(found)
    assert f"{FOLDER}/Customer.yaml" in error and "Sales.Customer.yaml" in error


def test_unknown_platform_folder_is_an_error():
    found = {"models/oracle/AW/x.yaml": yaml.safe_dump(table()),
             "models/oracle/AW/model.yaml": "platform: oracle\n"}

    assert "oracle" in only_error(found)


def test_manifest_platform_must_match_its_folder():
    error = only_error(files(table(), manifest={"platform": "postgres"}))
    assert MANIFEST in error and "postgres" in error and "sqlserver" in error


def test_model_without_manifest_is_an_error():
    found = files(table())
    del found[MANIFEST]

    error = only_error(found)
    assert FOLDER in error and "model.yaml" in error


def test_subject_area_lists_unknown_id():
    manifest = {"platform": "sqlserver", "subject_areas": {"Sales": ["aw.sales.gone"]}}
    error = only_error(files(table(), manifest=manifest))
    assert "Sales" in error and "aw.sales.gone" in error


def test_subject_area_lists_an_id_twice():
    manifest = {"platform": "sqlserver",
                "subject_areas": {"Sales": ["aw.sales.customer", "aw.sales.customer"]}}
    error = only_error(files(table(), manifest=manifest))
    assert "Sales" in error and "aw.sales.customer" in error


def test_table_in_no_area_and_in_two_areas_are_valid():
    manifest = {"platform": "sqlserver", "subject_areas": {
        "Sales": ["aw.sales.v_customer"], "Marketing": ["aw.sales.v_customer"]}}
    assert model_errors(files(table(), view(["aw.sales.customer"]), manifest=manifest)) == []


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
    other = named(table(id="aw2.sales.region", attributes=[]), "Sales", "Region")
    other["keys"] = {"primary": [], "unique": []}
    referring = table(relationships=[{
        "id": "aw.rel.customer__region", "to": "aw2.sales.region",
        "columns": {"CustomerID": "CustomerID"}, "cardinality": "many-to-one", "identifying": False,
    }])
    found = {**files(referring), **files(other, folder="models/sqlserver/AW2")}

    error = only_error(found)
    assert "refers to aw2.sales.region, which is in another model" in error


def test_unparseable_manifest_does_not_raise():
    found = files(table())
    found[MANIFEST] = "platform: ["

    assert MANIFEST in only_error(found)


@pytest.mark.parametrize("text", ["- a\n- b\n", "platform: 3\n", "platform: sqlserver\nextra: 1\n",
                                  "platform: sqlserver\nsubject_areas: {Sales: x}\n"])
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


def test_view_without_sql_is_reported():
    model = view([])
    del model["sql"]

    assert "sql" in only_error(files(model))


def test_same_id_in_two_files_is_reported():
    other = named(table(attributes=[]), "Sales", "Client")
    other["keys"] = {"primary": [], "unique": []}

    assert "aw.sales.customer" in only_error(files(table(), other))


@pytest.mark.parametrize("model", [
    table(relationships=[{
        "id": "aw.rel.x", "to": "aw.sales.gone", "columns": {"CustomerID": "CustomerID"},
        "cardinality": "many-to-one", "identifying": False,
    }]),
    view(["aw.sales.gone"]),
], ids=["relationship", "view"])
def test_reference_to_a_missing_object_is_reported(model):
    assert "aw.sales.gone, which no model defines" in only_error(files(model))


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
    loose = Platform(id="acme", name="Acme", aliases=(), namespace=None, file_stem="{zone}.{name}",
                     schema={"type": "object"}, guidance="")
    found = {"models/acme/M/x.yaml": yaml.safe_dump(table()), "models/acme/M/model.yaml": "platform: acme\n"}

    assert "{zone}.{name}" in only_error_with(found, {"acme": loose})


def only_error_with(found, platforms):
    errors = model_errors(found, platforms)
    assert len(errors) == 1, errors
    return errors[0]
