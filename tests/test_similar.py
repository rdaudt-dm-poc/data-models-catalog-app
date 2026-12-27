import hashlib
import re

import numpy as np
import pytest

from tools import similar

A, B = "models/p/A", "models/p/B"
CLIENT, SUPPLIER = "p.a.client", "p.a.supplier"


def table(name, folder=A, kind="table", description="", columns=("Name",), id=None):
    identifier = id or f"p.{folder[-1].lower()}.{name.lower()}"
    return {f"{folder}/{name}.yaml": {
        "id": identifier, "kind": kind, "description": description, "physical": {"name": name},
        "attributes": [{"description": "", "physical": {"name": c, "type": "int", "nullable": False}}
                       for c in columns]}}


BASE = {**table("Customer", description="A buyer."), **table("Vendor"), **table("Client", B, id="p.b.client")}


def fake(texts):
    """Bag of words, hashed to a fixed width so that separate calls line up."""
    out = np.zeros((len(texts), 256))
    for row, text in enumerate(texts):
        for word in re.findall(r"[a-z]+", text.lower()):
            out[row, int(hashlib.md5(word.encode()).hexdigest(), 16) % 256] += 1
    norms = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.where(norms == 0, 1, norms)


def explode(texts):
    raise OSError("no model")


def ids(found):
    return [c["id"] for c in found]


def test_candidates_come_from_the_same_model_only_and_are_ranked():
    found = similar.candidates(BASE, {**BASE, **table("Client", description="A buyer.")}, fake)
    assert ids(found[CLIENT]) == ["p.a.customer", "p.a.vendor"]
    assert [c["rank"] for c in found[CLIENT]] == [1, 2]


def test_two_new_tables_are_compared_with_each_other():
    head = {**BASE, **table("Client"), **table("Supplier")}
    found = similar.candidates(BASE, head, fake)
    assert SUPPLIER in ids(found[CLIENT]) and CLIENT in ids(found[SUPPLIER])
    assert CLIENT not in ids(found[CLIENT])


def test_a_renamed_table_and_a_view_are_not_new():
    head = {**table("Buyer", id="p.a.customer"), **table("Vendor"), **table("vOrders", kind="view"),
            **table("Client", B, id="p.b.client")}
    assert similar.new_tables(BASE, head) == []


def test_views_are_not_candidates():
    base = {**BASE, **table("vClient", kind="view")}
    found = similar.candidates(base, {**base, **table("Client")}, fake)
    assert "p.a.vclient" not in ids(found[CLIENT])


def test_a_table_without_description_or_useful_columns_is_still_searched():
    head = {**BASE, **table("Client", columns=("rowguid",))}
    assert similar.candidates(BASE, head, fake)[CLIENT]


def test_at_most_ten_candidates():
    base = {}
    for n in range(12):
        base.update(table(f"T{n}", id=f"p.a.t{n}"))
    assert len(similar.candidates(base, {**base, **table("Client")}, fake)[CLIENT]) == 10


def test_no_new_table_never_loads_the_embedder():
    assert similar.candidates(BASE, BASE, explode) == {}


def test_an_embedder_failure_is_a_search_error():
    with pytest.raises(similar.SearchError):
        similar.candidates(BASE, {**BASE, **table("Client")}, explode)


def test_the_only_table_of_a_model_has_no_candidates_and_loads_nothing():
    assert similar.candidates({}, table("Client"), explode) == {CLIENT: []}
