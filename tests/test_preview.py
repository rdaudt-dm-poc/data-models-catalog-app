from pathlib import Path

import pytest

from tools.preview import preview, working_files

ROOT = Path(__file__).parent.parent
FIXTURES = ROOT / "tests" / "fixtures"  # sample models: this repo holds none of its own
DETAIL = "models/sqlserver/AdventureWorks2019/Sales.SalesOrderDetail.yaml"


@pytest.fixture(scope="module")
def base():
    return working_files(FIXTURES)


def without_attribute(text, name):
    start = text.index(f"- id: sqlserver.aw2019.sales.sales_order_detail.{name}")
    end = text.index("- id: sqlserver.aw2019.sales.sales_order_detail.", start + 5)
    return text[:start] + text[end:]


def test_working_files_reads_uncommitted_models_with_repo_paths(tmp_path):
    (tmp_path / "models" / "sqlserver" / "DB").mkdir(parents=True)
    (tmp_path / "models" / "sqlserver" / "DB" / "S.New.yaml").write_text("id: x\n", encoding="utf-8")
    assert working_files(tmp_path) == {"models/sqlserver/DB/S.New.yaml": "id: x\n"}


def test_no_change_is_reported_as_such(base):
    text, ok = preview(base, base, "")
    assert ok and "No model file changed" in text


def test_a_breaking_change_shows_checks_class_and_who_is_downstream(base):
    head = {**base, DETAIL: without_attribute(base[DETAIL], "carrier_tracking_number")}
    text, ok = preview(base, head, "")
    assert not ok
    for part in (DETAIL, "change:breaking", "I-01", "Sales Overview report", "sqlserver.awdw2019.dbo.fact_internet_sales"):
        assert part in text


def test_a_justification_clears_the_blocking_finding(base):
    head = {**base, DETAIL: without_attribute(base[DETAIL], "carrier_tracking_number")}
    text, ok = preview(base, head, "Justification: tracking moves to the shipping system.")
    assert ok and "I-01" not in text


def test_invalid_models_stop_before_the_rules(base):
    text, ok = preview(base, {**base, DETAIL: "id: ["}, "")
    assert not ok and DETAIL in text and "Fix these first" in text


def test_a_change_to_subject_areas_only_passes_as_change_other(base):
    manifest = "models/sqlserver/AdventureWorks2019/model.yaml"
    head = {**base, manifest: base[manifest] + "  Cards:\n  - sqlserver.aw2019.sales.credit_card\n"}
    text, ok = preview(base, head, "")
    assert ok and "## model-schema\npass" in text and "change:other" in text
    assert "No model changes." in text and "## standards\npass" in text
