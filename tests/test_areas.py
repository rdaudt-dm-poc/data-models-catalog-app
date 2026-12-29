import copy
from pathlib import Path

import yaml

from tools import review
from tools.areas import section

FIXTURES = Path(__file__).parent / "fixtures"
AW = "models/sqlserver/AdventureWorks2019"
MANIFEST = f"{AW}/model.yaml"


def texts():
    return {p.relative_to(FIXTURES).as_posix(): p.read_text(encoding="utf-8")
            for p in (FIXTURES / "models").rglob("*.yaml")}


def with_new_table(base, area=None, new_area=None):
    """Head: one new table, optionally placed in an existing or a new area."""
    head = dict(base)
    source = next(p for p in base if p.startswith(AW) and not p.endswith("model.yaml"))
    table = yaml.safe_load(base[source])
    table["id"] = "sqlserver.aw2019.sales.brand_new"
    table["physical"]["name"] = "BrandNew"
    head[f"{AW}/Sales.BrandNew.yaml"] = yaml.safe_dump(table, sort_keys=False)
    manifest = yaml.safe_load(base[MANIFEST])
    if area:
        manifest["subject_areas"][area].append(table["id"])
    if new_area:
        manifest["subject_areas"][new_area] = [table["id"]]
    head[MANIFEST] = yaml.safe_dump(manifest, sort_keys=False)
    return head


def test_nothing_to_report_is_said_not_omitted():
    base = texts()
    assert "No new tables and no change to subject areas." in section(base, copy.deepcopy(base))


def test_a_new_table_in_no_area_is_warned_about():
    base = texts()
    text = section(base, with_new_table(base))
    assert "not assigned to any subject area" in text and "brand_new" in text


def test_the_proposed_area_is_reported_for_the_data_architect():
    base = texts()
    area = next(iter(yaml.safe_load(base[MANIFEST])["subject_areas"]))
    text = section(base, with_new_table(base, area=area))
    assert "Assignment proposed by the author" in text and area in text
    assert "not assigned" not in text


def test_a_new_area_is_called_out():
    base = texts()
    text = section(base, with_new_table(base, new_area="Brand New Area"))
    assert "New subject areas proposed" in text and "Brand New Area" in text


def test_moving_an_existing_table_is_reported():
    base = texts()
    manifest = yaml.safe_load(base[MANIFEST])
    area = next(iter(manifest["subject_areas"]))
    moved = manifest["subject_areas"][area].pop()
    manifest["subject_areas"]["Elsewhere"] = [moved]
    head = {**base, MANIFEST: yaml.safe_dump(manifest, sort_keys=False)}
    text = section(base, head)
    assert "Changes to existing assignments" in text and moved in text and "Elsewhere" in text


def test_the_review_comment_always_carries_the_section():
    body = review.comment(None, 0, "a" * 40, reason="x", areas_text="## Subject areas\n\nhello")
    assert "## Subject areas" in body
