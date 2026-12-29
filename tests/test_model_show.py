from pathlib import Path

import yaml

from tools.model_show import load, render

ROOT = Path(__file__).parent / "fixtures"
SHIFT = "sqlserver.aw2019.human_resources.shift"
PATH = "models/sqlserver/AdventureWorks2019/HumanResources.Shift.yaml"


def files():
    return load(ROOT)


def test_a_table_is_shown_with_columns_key_and_area():
    text = render(files(), ["shift"])
    assert SHIFT in text and "ShiftID tinyint PK not null" in text and "areas: HumanResources" in text


def test_a_column_added_since_is_shown_because_the_files_are_read_each_time():
    data = files()
    table = yaml.safe_load(data[PATH])
    table["attributes"].append({"id": SHIFT + ".notes", "description": "Added in the editor.",
                                "physical": {"name": "Notes", "type": "nvarchar(50)", "nullable": True}})
    data[PATH] = yaml.safe_dump(table, sort_keys=False)
    assert "Notes nvarchar(50) null: Added in the editor." in render(data, ["shift"])


def test_patterns_match_name_schema_name_and_id_and_unmatched_says_so():
    assert SHIFT in render(files(), ["humanresources.shift"])
    assert SHIFT in render(files(), ["*.human_resources.shi*"])
    assert render(files(), ["nothing_like_this"]).startswith("No table matches")
