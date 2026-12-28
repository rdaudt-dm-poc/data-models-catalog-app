import json

import numpy as np
import pytest

from tools import similar
from tools.catalog import FILE, CatalogError, key, load


def entry(**kw):
    base = {"service": "local-sqlserver", "database": "AdventureWorks2019", "schema": "HumanResources",
            "table": "Employee", "column": "LoginID", "type": "nvarchar(256)", "nullable": False,
            "description": "", "level": "Restricted", "category": "Credential", "decided_by": "pattern"}
    return {**base, **kw}


def write(tmp_path, columns, exported_at="2026-12-28"):
    target = tmp_path / FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"exported_at": exported_at, "columns": columns}), encoding="utf-8")


def fake_embed(texts):
    """Unit vectors keyed on the word Phone."""
    return np.array([[1.0, 0.0] if "phone" in t.lower() else [0.0, 1.0] for t in texts])


def test_lookup_ignores_case_and_keeps_dots(tmp_path):
    write(tmp_path, [entry(table="vJobCandidate", column="Name.First")])
    catalog = load(tmp_path)
    assert catalog.lookup(key("LOCAL-SQLSERVER", "adventureworks2019", "humanresources",
                              "vjobcandidate", "name.first"))["column"] == "Name.First"


@pytest.mark.parametrize("text", ["", "{", "[]", '{"exported_at": "x"}',
                                  '{"exported_at": "x", "columns": [{}]}'])
def test_bad_file_is_a_catalog_error(tmp_path, text):
    (tmp_path / "catalog").mkdir()
    (tmp_path / FILE).write_text(text, encoding="utf-8")
    with pytest.raises(CatalogError):
        load(tmp_path)


def test_missing_file_is_a_catalog_error(tmp_path):
    with pytest.raises(CatalogError):
        load(tmp_path)


def test_unknown_level_is_a_catalog_error(tmp_path):
    write(tmp_path, [entry(level="Secret")])
    with pytest.raises(CatalogError):
        load(tmp_path)


def test_neighbours_rank_similar_columns_first_and_skip_the_own_key(tmp_path):
    write(tmp_path, [entry(table="Person", column="Phone", level="Confidential", category="Contact"),
                     entry(table="Orders", column="OrderDate", level="Internal", category=None)])
    catalog = load(tmp_path)
    result = catalog.neighbours([{"id": "a", "table": "Person", "column": "MobilePhone"}], fake_embed)
    assert result["a"][0]["column"] == "Phone"
    own = key("local-sqlserver", "AdventureWorks2019", "HumanResources", "Person", "Phone")
    result = catalog.neighbours([{"id": "a", "table": "Person", "column": "Phone", "key": own}], fake_embed)
    assert [c["column"] for c in result["a"]] == ["OrderDate"]


def test_failed_embedding_is_a_search_error(tmp_path):
    write(tmp_path, [entry()])
    def boom(texts):
        raise OSError("no model")
    with pytest.raises(similar.SearchError):
        load(tmp_path).neighbours([{"id": "a", "table": "T", "column": "C"}], boom)
