from pathlib import Path

import pytest
import yaml

import tools.erd_edit as erd_edit
from tools.erd_edit import EditError, apply_edit, dump
from tools.preview import working_files
from tools.validate import model_errors

MODEL = "models/sqlserver/AdventureWorks2019"
BUILD = f"{MODEL}/dbo.AWBuildVersion.yaml"
BUILD_ID = "sqlserver.aw2019.dbo.aw_build_version"
SHIFT = "sqlserver.aw2019.human_resources.shift"
DEPARTMENT = "sqlserver.aw2019.human_resources.department"
PERSON = "sqlserver.aw2019.person.person"
EMPLOYEE = "sqlserver.aw2019.human_resources.employee"


def files() -> dict[str, str]:
    return working_files(Path("tests/fixtures"))


def merged(base: dict[str, str], result: dict[str, str | None]) -> dict[str, str]:
    out = {**base, **{p: t for p, t in result.items() if t is not None}}
    return {p: t for p, t in out.items() if result.get(p, "") is not None}


def column(name="Notes", **extra):
    return {"name": name, "type": "nvarchar(50)", "nullable": True, "description": "Free text.",
            "logical_name": "", "pk": False, **extra}


def test_dump_round_trips_every_fixture_file():
    for path, text in files().items():
        assert text.replace("\r\n", "\n") == dump(yaml.safe_load(text), None), path


def test_dump_keeps_crlf():
    text = dump({"a": [1, 2], "b": "x"}, "a\r\nb")
    assert "\r\n" in text
    assert "\n" not in text.replace("\r\n", "")


def test_add_column_writes_only_that_file():
    result = apply_edit(files(), {"op": "add_column", "table": BUILD_ID, "column": column("Release Notes")})
    assert list(result) == [BUILD]
    added = yaml.safe_load(result[BUILD])["attributes"][-1]
    assert added["id"] == f"{BUILD_ID}.release_notes"
    assert added["physical"] == {"name": "Release Notes", "type": "nvarchar(50)", "nullable": True}


def test_update_column_rename_keeps_id():
    column_id = f"{BUILD_ID}.version_date"
    result = apply_edit(files(), {"op": "update_column", "id": column_id,
                                  "fields": {"name": "VersionStamp", "type": "datetime2"}})
    data = yaml.safe_load(result[BUILD])
    found = next(a for a in data["attributes"] if a["id"] == column_id)
    assert found["physical"]["name"] == "VersionStamp" and found["physical"]["type"] == "datetime2"


def test_delete_column_removes_it_from_primary_key():
    result = apply_edit(files(), {"op": "delete_column", "id": f"{BUILD_ID}.system_information_id"})
    data = yaml.safe_load(result[BUILD])
    assert data["keys"]["primary"] == []
    assert all(a["physical"]["name"] != "SystemInformationID" for a in data["attributes"])


def test_delete_column_in_relationship_is_rejected_and_names_the_table():
    with pytest.raises(EditError) as error:
        apply_edit(files(), {"op": "delete_column", "id": f"{EMPLOYEE}.business_entity_id"})
    assert "HumanResources.Employee.yaml" in str(error.value)


def test_add_table_creates_file_named_by_file_stem():
    base = files()
    result = apply_edit(base, {"op": "add_table", "model": MODEL, "schema": "Sales", "name": "Widget",
                               "kind": "table", "description": "A widget.", "owner": "sales-team",
                               "columns": [column("WidgetID", type="int", nullable=False, pk=True)],
                               "primary": ["WidgetID"]})
    path = f"{MODEL}/Sales.Widget.yaml"
    assert list(result) == [path]
    data = yaml.safe_load(result[path])
    assert data["id"].startswith("sqlserver.aw2019.sales.")
    assert data["physical"]["database"] == "AdventureWorks2019"
    assert data["keys"]["primary"] == ["WidgetID"]
    assert model_errors(merged(base, result)) == model_errors(base)


def test_add_table_adds_to_area():
    result = apply_edit(files(), {"op": "add_table", "model": MODEL, "schema": "Sales", "name": "Widget",
                                  "kind": "table", "description": "A widget.", "owner": "sales-team",
                                  "columns": [column("WidgetID", type="int", nullable=False)],
                                  "primary": ["WidgetID"], "area": "Sales"})
    manifest = yaml.safe_load(result[f"{MODEL}/model.yaml"])
    new_id = yaml.safe_load(result[f"{MODEL}/Sales.Widget.yaml"])["id"]
    assert new_id in manifest["subject_areas"]["Sales"]


def test_add_table_over_an_existing_file_is_rejected():
    edit = {"op": "add_table", "model": MODEL, "schema": "dbo", "name": "ErrorLog", "kind": "table",
            "description": "", "owner": "x", "columns": [column()], "primary": []}
    with pytest.raises(EditError):
        apply_edit(files(), edit)


def test_delete_table_referenced_by_another_is_rejected():
    with pytest.raises(EditError) as error:
        apply_edit(files(), {"op": "delete_table", "id": PERSON})
    assert "HumanResources.Employee.yaml" in str(error.value)


def test_delete_unreferenced_table_removes_file_and_area_entry():
    result = apply_edit(files(), {"op": "delete_table", "id": "sqlserver.aw2019.dbo.error_log"})
    assert result[f"{MODEL}/dbo.ErrorLog.yaml"] is None
    manifest = yaml.safe_load(result[f"{MODEL}/model.yaml"])
    assert "sqlserver.aw2019.dbo.error_log" not in manifest["subject_areas"]["dbo"]


def test_set_table_rename_moves_file_and_keeps_id():
    result = apply_edit(files(), {"op": "set_table", "id": BUILD_ID, "fields": {"name": "BuildVersion"}})
    new = f"{MODEL}/dbo.BuildVersion.yaml"
    assert result[BUILD] is None
    data = yaml.safe_load(result[new])
    assert data["id"] == BUILD_ID and data["physical"]["name"] == "BuildVersion"


def test_set_table_description():
    result = apply_edit(files(), {"op": "set_table", "id": BUILD_ID,
                                  "fields": {"description": "New.", "logical_name": "Build"}})
    data = yaml.safe_load(result[BUILD])
    assert data["description"] == "New." and data["logical"]["name"] == "Build"


def test_add_and_delete_relationship():
    base = files()
    result = apply_edit(base, {"op": "add_relationship", "table": SHIFT, "to": DEPARTMENT,
                               "columns": {"ShiftID": "DepartmentID"}, "cardinality": "many-to-one",
                               "identifying": False})
    path = f"{MODEL}/HumanResources.Shift.yaml"
    assert list(result) == [path]
    rel = yaml.safe_load(result[path])["relationships"][-1]
    assert rel["id"] == "sqlserver.aw2019.rel.shift__department"
    assert rel["to"] == DEPARTMENT and rel["columns"] == {"ShiftID": "DepartmentID"}
    after = merged(base, result)
    result = apply_edit(after, {"op": "delete_relationship", "id": rel["id"]})
    assert yaml.safe_load(result[path])["relationships"] == []


def test_update_relationship():
    result = apply_edit(files(), {"op": "update_relationship",
                                  "id": "sqlserver.aw2019.rel.employee__person",
                                  "fields": {"cardinality": "many-to-one", "identifying": False}})
    rel = yaml.safe_load(result[f"{MODEL}/HumanResources.Employee.yaml"])["relationships"][0]
    assert rel["cardinality"] == "many-to-one" and rel["identifying"] is False


def test_relationship_to_unknown_table_is_rejected():
    with pytest.raises(EditError):
        apply_edit(files(), {"op": "add_relationship", "table": SHIFT, "to": "sqlserver.aw2019.dbo.nope",
                             "columns": {"ShiftID": "X"}, "cardinality": "one-to-many", "identifying": False})


def test_relationship_to_other_model_is_rejected():
    with pytest.raises(EditError) as error:
        apply_edit(files(), {"op": "add_relationship", "table": SHIFT,
                             "to": "sqlserver.awdw2019.dbo.database_log",
                             "columns": {"ShiftID": "X"}, "cardinality": "one-to-many", "identifying": False})
    assert "another model" in str(error.value)


def test_set_table_yaml_replaces_file():
    text = files()[BUILD].replace("Current version number", "Version number")
    result = apply_edit(files(), {"op": "set_table_yaml", "id": BUILD_ID, "text": text})
    assert "Version number of the AdventureWorks" in result[BUILD]


def test_set_table_yaml_with_bad_yaml_or_changed_id_is_rejected():
    with pytest.raises(EditError):
        apply_edit(files(), {"op": "set_table_yaml", "id": BUILD_ID, "text": "a: [unclosed"})
    changed = files()[BUILD].replace(f"id: {BUILD_ID}\n", "id: sqlserver.aw2019.dbo.other\n", 1)
    with pytest.raises(EditError):
        apply_edit(files(), {"op": "set_table_yaml", "id": BUILD_ID, "text": changed})


def test_edit_that_changes_nothing_returns_empty():
    description = yaml.safe_load(files()[BUILD])["description"]
    assert apply_edit(files(), {"op": "set_table", "id": BUILD_ID, "fields": {"description": description}}) == {}


def test_existing_errors_do_not_block_an_unrelated_edit():
    base = files()
    base[f"{MODEL}/Sales.Store.yaml"] = "a: [unclosed"
    assert apply_edit(base, {"op": "add_column", "table": BUILD_ID, "column": column()})


def test_edit_that_adds_an_error_is_rejected():
    with pytest.raises(EditError):
        apply_edit(files(), {"op": "add_column", "table": BUILD_ID, "column": column(type="")})


def test_an_added_column_has_no_classification():
    result = apply_edit(files(), {"op": "add_column", "table": BUILD_ID, "column": column()})
    text = next(t for p, t in result.items() if t and "Notes" in t)
    assert "classification" not in text[text.index("name: Notes"):]


def test_an_edit_keeps_the_classification_the_column_already_has():
    column_id = f"{DEPARTMENT}.group_name"
    result = apply_edit(files(), {"op": "update_column", "id": column_id, "fields": {"description": "New."}})
    assert next(t for t in result.values() if t and column_id in t).count("classification: unclassified") >= 1


def test_does_not_mutate_input():
    base = files()
    copy = dict(base)
    apply_edit(base, {"op": "add_column", "table": BUILD_ID, "column": column()})
    assert base == copy


def test_unknown_op_or_missing_field_raises_edit_error():
    with pytest.raises(EditError):
        apply_edit(files(), {"op": "explode"})
    with pytest.raises(EditError):
        apply_edit(files(), {"op": "add_column", "table": BUILD_ID})
    with pytest.raises(EditError):
        apply_edit(files(), {"op": "delete_table", "id": "sqlserver.aw2019.dbo.nope"})


def test_hostile_names_are_data():
    for name in ("</script><img src=x>", "__proto__"):
        result = apply_edit(files(), {"op": "add_column", "table": BUILD_ID, "column": column(name)})
        added = yaml.safe_load(result[BUILD])["attributes"][-1]
        assert added["physical"]["name"] == name
        assert added["id"].startswith(f"{BUILD_ID}.")


def test_hostile_table_name_cannot_escape_the_folder():
    with pytest.raises(EditError):
        apply_edit(files(), {"op": "add_table", "model": MODEL, "schema": "dbo", "name": "../../x",
                             "kind": "table", "description": "", "owner": "x", "columns": [column()],
                             "primary": []})


def crlf(base: dict[str, str], *paths: str) -> dict[str, str]:
    return {p: (t.replace("\n", "\r\n") if p in paths else t) for p, t in base.items()}


def test_edited_crlf_file_keeps_crlf():
    base = crlf(files(), BUILD)
    result = apply_edit(base, {"op": "add_column", "table": BUILD_ID, "column": column()})
    assert "\r\n" in result[BUILD] and "\n" not in result[BUILD].replace("\r\n", "")


def test_moved_file_keeps_the_line_ending_of_its_own_source_in_a_mixed_folder():
    # the first file of the folder is LF; the renamed one is CRLF
    base = crlf(files(), BUILD)
    result = apply_edit(base, {"op": "set_table", "id": BUILD_ID, "fields": {"name": "BuildVersion"}})
    moved = result[f"{MODEL}/dbo.BuildVersion.yaml"]
    assert result[BUILD] is None
    assert "\r\n" in moved and "\n" not in moved.replace("\r\n", "")
    base = crlf(files(), f"{MODEL}/dbo.ErrorLog.yaml")
    result = apply_edit(base, {"op": "set_table", "id": BUILD_ID, "fields": {"name": "BuildVersion"}})
    assert "\r" not in result[f"{MODEL}/dbo.BuildVersion.yaml"]


def test_existing_error_in_a_renamed_file_does_not_block_the_rename():
    base = files()
    broken = base[BUILD].replace("classification: unclassified", "classification: nonsense", 1)
    base[BUILD] = broken
    assert any("AWBuildVersion" in e for e in model_errors({p: t for p, t in base.items() if p.startswith(MODEL)}))
    result = apply_edit(base, {"op": "set_table", "id": BUILD_ID, "fields": {"name": "BuildVersion"}})
    assert result[BUILD] is None and f"{MODEL}/dbo.BuildVersion.yaml" in result


def test_second_edit_on_the_result_runs_model_errors_once(monkeypatch):
    calls = []
    real = erd_edit.model_errors
    monkeypatch.setattr(erd_edit, "model_errors", lambda f, p=None: calls.append(1) or real(f, p))
    erd_edit._ERRORS.clear()
    base = files()
    first = apply_edit(base, {"op": "add_column", "table": BUILD_ID, "column": column("One")})
    assert len(calls) == 2
    second = apply_edit(merged(base, first), {"op": "add_column", "table": BUILD_ID, "column": column("Two")})
    assert len(calls) == 3
    names = [a["physical"]["name"] for a in yaml.safe_load(second[BUILD])["attributes"]]
    assert names[-2:] == ["One", "Two"]


def test_a_file_changed_between_calls_is_not_served_from_the_cache():
    erd_edit._ERRORS.clear()
    base = files()
    apply_edit(base, {"op": "add_column", "table": BUILD_ID, "column": column("One")})
    other = f"{MODEL}/dbo.ErrorLog.yaml"
    base[other] = base[other].replace("classification: unclassified", "classification: nonsense", 1)
    result = apply_edit(base, {"op": "add_column", "table": BUILD_ID, "column": column("One")})
    assert list(result) == [BUILD]
    with pytest.raises(EditError):
        apply_edit(base, {"op": "add_column", "table": BUILD_ID, "column": column("Bad", type="")})


def test_malformed_relationship_columns_or_physical_raise_edit_error():
    base = files()
    path = f"{MODEL}/HumanResources.Employee.yaml"
    base[path] = base[path].replace("    BusinessEntityID: BusinessEntityID", "    - BusinessEntityID", 1)
    with pytest.raises(EditError):
        apply_edit(base, {"op": "update_column", "id": f"{EMPLOYEE}.business_entity_id",
                          "fields": {"name": "Renamed"}})
    base = files()
    for p in [p for p in base if p.startswith(MODEL) and not p.endswith("model.yaml")]:
        base[p] = base[p].replace("  service: local-sqlserver\n", "", 1)
    with pytest.raises(EditError):
        apply_edit(base, {"op": "add_table", "model": MODEL, "schema": "Sales", "name": "Widget",
                          "kind": "table", "description": "", "owner": "x", "columns": [column()],
                          "primary": []})


def test_concurrent_edits_on_distinct_contents_do_not_break_the_cache():
    from concurrent.futures import ThreadPoolExecutor

    erd_edit._ERRORS.clear()
    base = files()

    def edit(n):
        text = base[BUILD].replace("Current version", f"Current{n} version")
        result = apply_edit({**base, BUILD: text},
                            {"op": "add_column", "table": BUILD_ID, "column": column(f"Col{n}")})
        return n, yaml.safe_load(result[BUILD])

    with ThreadPoolExecutor(max_workers=6) as pool:
        done = list(pool.map(edit, range(6)))
    for n, data in done:
        assert data["attributes"][-1]["physical"]["name"] == f"Col{n}"
        assert data["description"].startswith(f"Current{n} version")
    assert len(erd_edit._ERRORS) <= erd_edit._ERRORS_KEPT


DEPARTMENT_FILE = f"{MODEL}/HumanResources.Department.yaml"


def test_update_column_rename_to_an_existing_name_is_refused_and_keys_stay():
    base = files()
    with pytest.raises(EditError, match="table HumanResources.Department already has a column named Name"):
        apply_edit(base, {"op": "update_column", "id": f"{DEPARTMENT}.group_name",
                          "fields": {"name": "Name"}})
    assert base == files()  # nothing was applied
    assert yaml.safe_load(base[DEPARTMENT_FILE])["keys"]["primary"] == ["DepartmentID"]


def test_set_table_yaml_with_a_duplicate_column_name_is_refused():
    base = files()
    data = yaml.safe_load(base[DEPARTMENT_FILE])
    twin = yaml.safe_load(yaml.safe_dump(data["attributes"][0]))
    twin["id"] = f"{DEPARTMENT}.twin"
    data["attributes"].append(twin)
    with pytest.raises(EditError, match="table HumanResources.Department already has a column named"):
        apply_edit(base, {"op": "set_table_yaml", "id": DEPARTMENT, "text": dump(data, None)})


def test_add_column_with_an_existing_name_is_refused_with_the_table_name():
    with pytest.raises(EditError, match="table HumanResources.Department already has a column named Name"):
        apply_edit(files(), {"op": "add_column", "table": DEPARTMENT, "column": column("Name")})


def test_rename_round_trip_keeps_keys_and_indexes():
    base = files()
    first = apply_edit(base, {"op": "update_column", "id": f"{DEPARTMENT}.name", "fields": {"name": "Title"}})
    second = apply_edit(merged(base, first), {"op": "update_column", "id": f"{DEPARTMENT}.name",
                                              "fields": {"name": "Name"}})
    before = yaml.safe_load(base[DEPARTMENT_FILE])
    after = yaml.safe_load(second[DEPARTMENT_FILE])
    assert after["keys"] == before["keys"] and after.get("indexes") == before.get("indexes")


def test_add_table_with_empty_owner_reports_only_the_owner_problem():
    area = next(iter(yaml.safe_load(files()[f"{MODEL}/model.yaml"])["subject_areas"]))
    edit = {"op": "add_table", "model": MODEL, "schema": "Sales", "name": "Widget", "kind": "table",
            "description": "A widget.", "owner": "", "columns": [column("WidgetID", type="int", pk=True)],
            "primary": ["WidgetID"], "area": area}
    with pytest.raises(EditError) as raised:
        apply_edit(files(), edit)
    assert "owner" in str(raised.value) and "subject area" not in str(raised.value)


def _add_named(name, schema="HumanResources", **extra):
    return {"op": "add_table", "model": MODEL, "schema": schema, "name": name, "kind": "table",
            "description": "A widget.", "owner": "hr", "columns": [column("WidgetID", type="int", pk=True)],
            "primary": ["WidgetID"], **extra}


def test_add_table_whose_file_differs_only_in_letter_case_is_refused():
    with pytest.raises(EditError) as raised:
        apply_edit(files(), _add_named("department"))
    assert "different letter case" in str(raised.value)


def test_case_only_rename_is_refused_with_two_steps_advice():
    with pytest.raises(EditError) as raised:
        apply_edit(files(), {"op": "set_table", "id": SHIFT, "fields": {"name": "shift"}})
    assert "two steps" in str(raised.value)


def test_rename_onto_another_tables_file_name_in_a_different_case_is_refused():
    with pytest.raises(EditError) as raised:
        apply_edit(files(), {"op": "set_table", "id": SHIFT, "fields": {"name": "department"}})
    assert "different letter case" in str(raised.value)


@pytest.mark.parametrize("name", ["a:b", "a*b", "a|b", "a?b", 'a"b', "a<b", "a>b", "a\x00b", "a\tb",
                                  "Widget.", "Widget ", "x" * 200])
def test_names_that_cannot_be_file_names_are_refused(name):
    with pytest.raises(EditError) as raised:
        apply_edit(files(), _add_named(name, area="HumanResources"))
    assert "cannot be used in a file name" in str(raised.value)


@pytest.mark.parametrize("schema", ["CON", "nul", "Com1", "lpt9", "aux", "PRN"])
def test_windows_device_names_are_refused_as_file_names(schema):
    with pytest.raises(EditError) as raised:
        apply_edit(files(), _add_named("Widget", schema=schema))
    assert "cannot be used in a file name" in str(raised.value)


def test_a_rename_to_a_name_that_cannot_be_a_file_name_is_refused():
    with pytest.raises(EditError) as raised:
        apply_edit(files(), {"op": "set_table", "id": SHIFT, "fields": {"name": "Shift:2"}})
    assert "cannot be used in a file name" in str(raised.value)
