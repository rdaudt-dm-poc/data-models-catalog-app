import hashlib
import re
from pathlib import Path

import numpy as np
import pytest
import yaml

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


# --- the command the assistant runs while drafting

@pytest.fixture
def repo(tmp_path, monkeypatch):
    for path, model in BASE.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(yaml.safe_dump(model), encoding="utf-8")
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    monkeypatch.setattr(similar, "default_embedder", lambda: fake)


def test_the_command_lists_the_candidates(repo, capsys):
    assert similar.main(["--model", A, "--name", "Client", "--columns", "Name,Email"]) == 0
    out = capsys.readouterr().out
    assert "p.a.customer" in out and "A buyer." in out and "p.b.client" not in out


def test_the_command_says_when_the_search_did_not_run(repo, monkeypatch, capsys):
    monkeypatch.setattr(similar, "default_embedder", lambda: explode)
    assert similar.main(["--model", A, "--name", "Client"]) == 1
    assert "did not run" in capsys.readouterr().out


def test_the_command_does_not_report_a_missing_model_as_no_candidates(repo, capsys):
    assert similar.main(["--model", "models/p/Nope", "--name", "Client"]) == 1
    assert "did not run" in capsys.readouterr().out


def test_a_signal_that_says_nothing_does_not_order_the_candidates():
    # No columns: every table ties on them, and file order must not count.
    base = {**table("Aardvark"), **table("Customer", description="A buyer of goods.")}
    head = {**base, **table("Client", description="A buyer of goods.", columns=())}
    found = similar.candidates(base, head, fake)[CLIENT]
    assert ids(found) == ["p.a.customer", "p.a.aardvark"]
    assert similar._ranks(np.zeros(3)).tolist() == [1, 1, 1]


def test_every_library_of_the_search_is_pinned():
    lines = [l for l in Path("requirements-similar.txt").read_text(encoding="utf-8").splitlines()
             if l and not l.startswith("#")]
    assert all("==" in l for l in lines)
    names = {l.split("==")[0].lower() for l in lines}
    assert {"sentence-transformers", "transformers", "tokenizers", "huggingface-hub",
            "scikit-learn", "scipy", "safetensors"} <= names
