from tools.diff_classify import classify
from tools.impact import assess
from tools.lineage import FileLineage


def doc(name, nullable=False):
    """A model on a platform whose physical block is only {name} (the docdb fixture's shape)."""
    return {"id": "d1", "kind": "table", "description": "x", "owner": "o",
            "physical": {"name": name},
            "attributes": [{"id": "a1", "description": "x", "classification": "none",
                            "physical": {"name": "Id", "type": "string", "nullable": nullable}}]}


def test_classify_runs_on_a_model_with_only_a_physical_name():
    base = {"models/docdb/M/Orders.yaml": doc("Orders")}
    assert classify(base, base) == []
    changes = classify(base, {"models/docdb/M/Orders.yaml": doc("Order")})
    assert [(c.kind, c.detail) for c in changes] == [("object_renamed", "now Order")]


def test_impact_runs_on_a_model_with_only_a_physical_name():
    base = {"p": doc("Orders")}
    head = {"p": doc("Orders", nullable=True)}
    assess(classify(base, head), base, FileLineage({"edges": [], "consumers": []}))
