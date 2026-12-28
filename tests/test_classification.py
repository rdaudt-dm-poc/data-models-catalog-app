import pytest

from tools.classification import CATEGORIES, LEVELS, classify_name, load_patterns


@pytest.mark.parametrize("name, expected", [
    (("Person", "Person", "LastName"), ("Confidential", "Identity")),
    (("HumanResources", "vJobCandidate", "Name.First"), ("Confidential", "Identity")),
    (("HumanResources", "Employee", "NationalIDNumber"), ("Restricted", "GovernmentID")),
    (("HumanResources", "EmployeePayHistory", "Rate"), ("Restricted", "Compensation")),
    (("Sales", "SalesTaxRate", "TaxRate"), None),
    (("dbo", "FactSalesQuota", "DateKey"), None),
    (("Production", "Product", "Name"), ("Public", None)),
    (("Person", "ContactType", "Name"), None),
    (("Purchasing", "vVendorWithAddresses", "AddressLine1"), None),
    (("PERSON", "person", "lastname"), ("Confidential", "Identity")),
])
def test_classify_name(name, expected):
    assert classify_name(*name, load_patterns()) == expected


def test_patterns_use_only_known_levels_and_categories():
    patterns = load_patterns()
    assert set(patterns["categories"]) == set(CATEGORIES)
    assert {c["level"] for c in patterns["categories"].values()} <= set(LEVELS)
    assert set(patterns["levels"]) <= set(LEVELS)
