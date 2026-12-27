"""Retrieval with the real embedding model on the sample models. Skipped without the libraries."""

from pathlib import Path

import pytest

from tools import similar
from tools.layout import load_models
from tools.preview import working_files

pytest.importorskip("sentence_transformers")

FIXTURES = Path(__file__).parent / "fixtures"
MODELS = {"AW": "models/sqlserver/AdventureWorks2019", "DW": "models/sqlserver/AdventureWorksDW2019"}

CLIENT = ("Client", "A person or organization that buys our products.",
          ["ClientID", "ClientName", "AccountNumber", "Territory", "EmailAddress"])
STAFF = ("Staff", "A person who works for the company.",
         ["StaffID", "JobTitle", "BirthDate", "HireDate", "VacationHours"])
ITEM = ("Item", "Goods we make or sell.", ["ItemID", "ItemName", "ItemCode", "Colour", "ListPrice"])

CASES = [
    ("AW", CLIENT, "Sales.Customer"),
    ("AW", ("Client", "", ["ClientID", "ClientName"]), "Sales.Customer"),
    ("AW", ("Supplier", "A company from which we purchase parts and goods.",
            ["SupplierID", "SupplierName", "AccountNumber", "CreditRating", "IsActive"]), "Purchasing.Vendor"),
    ("AW", STAFF, "HumanResources.Employee"),
    ("AW", ITEM, "Production.Product"),
    ("AW", ("PurchaseRequest", "An order placed with a supplier.",
            ["RequestID", "SupplierID", "OrderDate", "ShipDate", "TotalAmount"]), "Purchasing.PurchaseOrderHeader"),
    ("DW", CLIENT, "dbo.DimCustomer"),
    ("DW", STAFF, "dbo.DimEmployee"),
    ("DW", ITEM, "dbo.DimProduct"),
]


@pytest.fixture(scope="module")
def base():
    return load_models(working_files(FIXTURES))


@pytest.fixture(scope="module")
def embed():
    return similar.default_embedder()


@pytest.mark.parametrize("model, proposal, expected", CASES,
                         ids=[f"{m}-{p[0]}-{i}" for i, (m, p, _) in enumerate(CASES)])
def test_the_expected_table_is_among_the_candidates(base, embed, model, proposal, expected):
    name, description, columns = proposal
    new = {"id": "new.table", "kind": "table", "description": description, "physical": {"name": name},
           "attributes": [{"description": "", "physical": {"name": c, "type": "int", "nullable": False}}
                          for c in columns]}
    folder = MODELS[model]
    head = {**base, f"{folder}/New.{name}.yaml": new}
    found = [c["path"] for c in similar.candidates(base, head, embed)["new.table"]]
    assert f"{folder}/{expected}.yaml" in found, found
