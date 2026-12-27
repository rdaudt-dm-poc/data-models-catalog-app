import copy
from pathlib import Path

import pytest
import yaml

from tools import checks
from tools.layout import load_models
from tools.rules_md import render
from tools.lineage import FileLineage
from tools.platforms import load_platforms
from tools.standards import CHANGE_RULES, applicable, change_findings, findings, new_findings, report

ROOT = Path(__file__).parent.parent
FIXTURES = ROOT / "tests" / "fixtures"  # sample models: this repo holds none of its own
RULES = yaml.safe_load((ROOT / "standards" / "rules.yaml").read_text(encoding="utf-8"))
EXCEPTIONS = yaml.safe_load((ROOT / "standards" / "exceptions.yaml").read_text(encoding="utf-8"))


def attribute(name, type_="int", description="Something.", classification="internal",
              table="aw.s.invoice"):
    return {
        "id": f"{table}.{name.lower()}",
        "logical": {"name": name},
        "description": description,
        "physical": {"name": name, "type": type_, "nullable": False},
        "classification": classification,
    }


def invoice(**changes):
    return {
        "id": "aw.s.invoice", "kind": "table",
        "logical": {"name": "Invoice"},
        "description": "A bill.",
        "physical": {"service": "x", "database": "AW", "schema": "S", "name": "Invoice"},
        "owner": "s-team",
        "attributes": [attribute("InvoiceID")],
        "keys": {"primary": ["InvoiceID"], "unique": []},
        "relationships": [],
        **changes,
    }


def with_column(*args, **kwargs):
    model = invoice()
    model["attributes"].append(attribute(*args, **kwargs))
    return model


def renamed(name):
    model = invoice()
    model["physical"]["name"] = name
    model["keys"]["primary"] = [f"{name}ID"]
    model["attributes"] = [attribute(f"{name}ID")]
    return model


def keyed(name):
    return invoice(attributes=[attribute(name)], keys={"primary": [name], "unique": []})


def rules_hit(model, base=None):
    found = new_findings(base or {}, {"models/sqlserver/m/x.yaml": model}, RULES, [])
    return sorted({finding.rule for finding in found})


def test_a_clean_table_has_no_findings():
    assert rules_hit(invoice()) == []


@pytest.mark.parametrize("model, rule", [
    (renamed("invoice_line"), "N-01"),
    (renamed("Invoices"), "N-01"),
    (with_column("due_date"), "N-02"),
    (keyed("InvoiceKey"), "N-03"),
    (with_column("OrderQty"), "N-05"),
    (with_column("Order"), "N-05"),
    (with_column("Total", description=""), "D-01"),
    (invoice(description=" "), "D-01"),
    (invoice(keys={"primary": [], "unique": []}), "K-01"),
    (with_column("Notes", "ntext"), "T-01"),
    (with_column("Paid", "bit"), "T-02"),
    (with_column("EmailAddress", "nvarchar(50)", classification="unclassified"), "C-01"),
])
def test_each_deterministic_rule_catches_its_case(model, rule):
    assert rule in rules_hit(model)


@pytest.mark.parametrize("model", [
    renamed("Address"), renamed("OrderStatus"),
    with_column("PaidFlag", "bit"),
    with_column("EmailAddress", "nvarchar(50)", classification="pii"),
    with_column("EmailPromotion"),
], ids=["Address", "Status", "flag", "classified", "not-personal"])
def test_look_alikes_are_not_flagged(model):
    assert rules_hit(model) == []


def test_a_header_table_drops_the_suffix_in_its_key():
    model = renamed("InvoiceHeader")
    model["keys"]["primary"] = ["InvoiceID"]
    model["attributes"] = [attribute("InvoiceID")]

    assert rules_hit(model) == []


def customer_and_invoice(column, type_="int", target="CustomerID"):
    customer = invoice(id="aw.s.customer", attributes=[attribute("CustomerID", table="aw.s.customer")],
                       keys={"primary": ["CustomerID"], "unique": []})
    customer["physical"] = {**customer["physical"], "name": "Customer"}
    model = with_column(column, type_)
    model["relationships"] = [{"id": "aw.rel.i__c", "to": "aw.s.customer",
                               "columns": {column: target}, "cardinality": "many-to-one"}]
    return {"models/sqlserver/m/c.yaml": customer, "models/sqlserver/m/i.yaml": model}


@pytest.mark.parametrize("models, expected", [
    (customer_and_invoice("CustomerID"), []),
    (customer_and_invoice("BillToCustomerID"), []),
    (customer_and_invoice("BuyerID"), ["N-04"]),
    (customer_and_invoice("CustomerID", "bigint"), ["K-02"]),
    (customer_and_invoice("OldMissing", target="Missing"), ["K-02"]),
], ids=["same", "role-prefix", "name", "type", "missing-column"])
def test_relationship_rules(models, expected):
    assert sorted({f.rule for f in new_findings({}, models, RULES, [])}) == expected


def test_a_violation_already_on_main_is_not_reported_but_a_new_one_is():
    legacy = with_column("rowversion_old")
    changed = copy.deepcopy(legacy)
    changed["attributes"].append(attribute("new_one"))

    found = new_findings({"models/sqlserver/m/x.yaml": legacy}, {"models/sqlserver/m/x.yaml": changed}, RULES, [])

    assert [f.element for f in found] == ["aw.s.invoice.new_one"]


def test_renaming_a_bad_column_to_another_bad_name_is_reported():
    legacy = with_column("due_date")
    changed = copy.deepcopy(legacy)
    changed["attributes"][1]["physical"]["name"] = "due_day"

    assert rules_hit(changed, base={"models/sqlserver/m/x.yaml": legacy}) == ["N-02"]


def test_a_standing_exception_silences_only_its_rule_and_element():
    model = with_column("rowguid", "uniqueidentifier")
    exceptions = [{"rule": "N-02", "element": "*.rowguid", "reason": "x"}]

    assert new_findings({}, {"models/sqlserver/m/x.yaml": model}, RULES, exceptions) == []
    assert rules_hit(model) == ["N-02"]


def test_report_fails_on_blocking_findings_and_points_at_the_line():
    text = "id: aw.s.invoice\nattributes:\n- id: aw.s.invoice.due_date\n"
    model = with_column("due_date")
    found = new_findings({}, {"models/sqlserver/m/x.yaml": model}, RULES, [])

    payload = report(found, {"models/sqlserver/m/x.yaml": text})

    assert payload["conclusion"] == "failure"
    annotation = payload["output"]["annotations"][0]
    assert (annotation["path"], annotation["start_line"]) == ("models/sqlserver/m/x.yaml", 3)
    assert annotation["annotation_level"] == "failure"
    assert "N-02" in payload["output"]["summary"]


def test_advisory_findings_alone_do_not_fail_the_check():
    found = new_findings({}, {"models/sqlserver/m/x.yaml": with_column("Paid", "bit")}, RULES, [])

    payload = report(found, {"models/sqlserver/m/x.yaml": ""})

    assert payload["conclusion"] == "success"
    assert payload["output"]["annotations"][0]["annotation_level"] == "warning"


def test_every_deterministic_rule_has_a_check_or_says_why_not():
    enforced = {r["id"] for r in RULES
                if r["enforcement"] in ("deterministic", "both") and "not_enforced" not in r}

    assert enforced == set(checks.CHECKS) | CHANGE_RULES


def test_rules_md_is_up_to_date():
    assert (ROOT / "standards" / "RULES.md").read_text(encoding="utf-8") == render(RULES)


AW = "models/sqlserver/AdventureWorks2019"


def real_texts():
    return {p.relative_to(FIXTURES).as_posix(): p.read_text(encoding="utf-8")
            for p in (FIXTURES / "models").rglob("*.yaml")}


def real_models():
    return load_models(real_texts())


def test_demo_scenario_1_a_clean_added_column_is_green():
    base = real_models()
    head = copy.deepcopy(base)
    order = head[f"{AW}/Sales.SalesOrderHeader.yaml"]
    order["attributes"].append(attribute(
        "PromoCode", "nvarchar(20)", table="sqlserver.aw2019.sales.sales_order_header"))

    assert new_findings(base, head, RULES, EXCEPTIONS) == []


def test_demo_scenario_5_a_wrongly_named_key_breaks_only_n_03():
    base = real_models()
    target = invoice(
        id="sqlserver.aw2019.sales.sales_territory_target",
        attributes=[attribute("TerritoryTargetKey", table="sqlserver.aw2019.sales.sales_territory_target")],
        keys={"primary": ["TerritoryTargetKey"], "unique": []})
    target["physical"] = {**target["physical"], "name": "SalesTerritoryTarget"}
    head = {**base, f"{AW}/Sales.SalesTerritoryTarget.yaml": target}

    assert [f.rule for f in new_findings(base, head, RULES, EXCEPTIONS)] == ["N-03"]


# YAML 1.1 reads bare words such as Null or On as other types.
def test_every_word_list_in_the_catalog_holds_only_text():
    for rule in RULES:
        for words in rule.get("params", {}).values():
            assert all(isinstance(word, str) for word in words), rule["id"]


def test_i_01_asks_for_a_justification_when_something_downstream_uses_the_change():
    base = {"models/sqlserver/m/x.yaml": with_column("Total")}
    head = {"models/sqlserver/m/x.yaml": invoice()}
    graph = FileLineage({"generated_at": "2026-11-29", "consumers": [
        {"name": "Report", "reads": "aw.s.invoice", "select_star": True, "tolerance": "strict"}],
        "edges": []})

    found = change_findings(base, head, RULES, [], graph, "")

    assert [(f.rule, f.element) for f in found] == [("I-01", "aw.s.invoice.total")]
    assert found[0].message.startswith("Total was dropped and is used downstream")
    assert change_findings(base, head, RULES, [], graph, "Justification: unused") == []


def test_an_annotation_is_left_out_for_a_file_the_change_removed():
    found = new_findings({}, {"models/sqlserver/m/x.yaml": with_column("due_date")}, RULES, [])

    assert report(found, {})["output"]["annotations"] == []


def test_a_change_to_subject_areas_only_has_no_findings():
    base_texts = real_texts()
    manifest = yaml.safe_load(base_texts[f"{AW}/model.yaml"])
    manifest["subject_areas"]["Cards"] = ["sqlserver.aw2019.sales.credit_card"]
    head_texts = {**base_texts, f"{AW}/model.yaml": yaml.safe_dump(manifest, sort_keys=False)}
    base, head = load_models(base_texts), load_models(head_texts)
    graph = FileLineage.from_file(ROOT / "lineage" / "lineage.json")

    assert new_findings(base, head, RULES, EXCEPTIONS) == []
    assert change_findings(base, head, RULES, EXCEPTIONS, graph, "") == []


def rule(**changes):
    return {"id": "T-01", "severity": "blocking", "enforcement": "deterministic",
            "params": {"types": ["text"], "other": 1}, **changes}


def test_a_rule_without_platforms_applies_everywhere():
    assert [r["id"] for r in applicable([rule()], "docdb")] == ["T-01"]


def test_platforms_restrict_a_rule():
    rules = [rule(platforms=["sqlserver"])]
    model = with_column("Notes", "text")
    path = "models/docdb/m/x.yaml"

    assert applicable(rules, "docdb") == []
    assert findings({path: model}, rules) == []
    assert findings({path.replace("docdb", "sqlserver"): model}, rules)


def test_platform_params_override_params_key_by_key():
    original = rule(platform_params={"docdb": {"types": ["json"]}})

    (docdb,) = applicable([original], "docdb")
    (other,) = applicable([original], "sqlserver")

    assert docdb["params"] == {"types": ["json"], "other": 1}
    assert other["params"] == {"types": ["text"], "other": 1}
    assert original["params"]["types"] == ["text"]


def test_every_platform_named_in_rules_exists_in_the_registry():
    known = set(load_platforms())
    named = {p for r in RULES for p in [*r.get("platforms", []), *r.get("platform_params", {})]}

    assert named and named <= known


def test_physical_only_table_runs_every_check_without_error():
    model = invoice(description="")
    del model["logical"]
    for column in model["attributes"]:
        del column["logical"]
    path = "models/sqlserver/m/x.yaml"

    found = findings({path: model}, RULES)

    assert [(f.rule, f.element) for f in found] == [("D-01", "aw.s.invoice")]


def test_rules_md_lists_platforms():
    text = render([rule(id="A-01", statement="a", platforms=["sqlserver"]),
                   rule(id="A-02", statement="b")])

    assert "| Platforms |" in text
    assert "| sqlserver |" in text and "| all |" in text


def test_duplicate_tables_are_a_blocking_rule_judged_by_the_ai():
    catalog = yaml.safe_load((Path(__file__).parent.parent / "standards" / "rules.yaml").read_text(encoding="utf-8"))
    rule = next(r for r in catalog if r["id"] == "M-01")
    assert (rule["severity"], rule["enforcement"], rule["scope"]) == ("blocking", "ai", "change")
