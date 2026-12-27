# Duplicate detection POC: in-memory semantic search in GitHub Actions

## Goal

When a pull request proposes one or more new tables, find existing tables that may already cover it and advise the data architect. Example: a proposal adds `Client` when `Customer` already exists.

The check only advises. It must never approve, reject or merge a proposal.

## Approach

- Data models are files in Git. The `main` branch is the approved model and the only source of truth.
- Each run embeds the existing and proposed models on the runner's CPU, using `all-MiniLM-L6-v2` and CPU-only PyTorch.
- Similarity is calculated in memory with NumPy.
- An LLM classifies the top candidates. The data architect decides.

Vectors are recomputed on every run and never stored. Merging to `main` is therefore all it takes to add a table to the search, and no update job is needed. Keep retrieval behind a small interface so that another store can replace it later.

## What a prototype showed

Tested on 27 December 2026 with 102 tables and 844 columns from Microsoft's AdventureWorks OLTP and data warehouse install scripts (views not included).

- Embedding everything took about 2 seconds on a 2-core CPU, plus about 3 seconds to load the model.
- **One vector per table was not enough.** For `Client`, table name plus description ranked `Customer` 8th and `DimCustomer` 24th. Combining three signals ranked them 2nd and 5th.
- **A score cut-off does not separate good from bad.** `Client` scored 0.41 against `Customer`, while the unrelated `OfficeLease` scored 0.39 against `SalesTerritory`. Always pass the top candidates to the LLM and let it answer "unrelated".
- The data warehouse script has no descriptions at all, so those tables match less well.

## Model constraints

- `all-MiniLM-L6-v2` produces 384-dimension vectors and is English only.
- It reads at most 256 tokens and silently ignores the rest. Do not put a table's whole column list into one text. Embed columns separately.
- Split names into words before embedding: `PurchaseOrderHeader` becomes `Purchase Order Header`.

## Repository layout

```text
models/<database>/<schema>/<table>.yaml
detector/retrieval.py        semantic search (code below)
detector/main.py             load models, retrieve, classify, report
detector/requirements.txt
tests/cases.yaml             acceptance cases
.github/workflows/duplicate-check.yml
```

Model file, if no format has been chosen yet:

```yaml
name: Customer
type: table            # or view
description: Current customer information.
columns:
  - name: CustomerID
    type: int
    description: Primary key.
```

## Step 1: Create the model files

[done already]

## Step 2: Semantic search

This code was run against the AdventureWorks tables:

```python
import re

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
GENERIC = {"rowguid", "ModifiedDate"}  # columns found in most tables


def words(name):
    """PurchaseOrderHeader -> Purchase Order Header"""
    pattern = r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|_"
    return re.sub(pattern, " ", name)


def with_description(item):
    return f"{words(item['name'])}. {item.get('description') or ''}".strip()


def useful_columns(table):
    return [c for c in table["columns"] if c["name"] not in GENERIC]


def ranks(scores):
    """1 = best"""
    return (-scores).argsort().argsort() + 1


class Retriever:
    def __init__(self, tables):
        """tables: list of {id, name, description, columns: [{name, description}]}"""
        self.tables = tables
        self.model = SentenceTransformer(MODEL, revision=REVISION, device="cpu")
        self.names = self.embed([words(t["name"]) for t in tables])
        self.definitions = self.embed([with_description(t) for t in tables])
        pairs = [(i, c) for i, t in enumerate(tables) for c in useful_columns(t)]
        self.column_owner = np.array([i for i, _ in pairs])
        self.columns = self.embed([with_description(c) for _, c in pairs])

    def embed(self, texts):
        return self.model.encode(texts, normalize_embeddings=True)

    def column_scores(self, proposal):
        """Average, over the proposed columns, of the best match in each table."""
        scores = np.zeros(len(self.tables))
        proposed = useful_columns(proposal)
        if proposed:
            similarity = self.columns @ self.embed([with_description(c) for c in proposed]).T
            for i in np.unique(self.column_owner):
                scores[i] = similarity[self.column_owner == i].max(axis=0).mean()
        return scores

    def search(self, proposal, limit=10):
        signals = {
            "name": self.names @ self.embed([words(proposal["name"])])[0],
            "definition": self.definitions @ self.embed([with_description(proposal)])[0],
            "columns": self.column_scores(proposal),
        }
        fused = sum(1 / (60 + ranks(s)) for s in signals.values())
        return [
            {
                "id": self.tables[i]["id"],
                "rank": position,
                "signals": {k: round(float(s[i]), 3) for k, s in signals.items()},
            }
            for position, i in enumerate((-fused).argsort()[:limit], start=1)
        ]
```

Each signal ranks all tables, and the ranks are merged with reciprocal rank fusion. This avoids comparing raw scores from different signals.

Extend `GENERIC` with other columns that appear in most tables.

## Step 3: Gather what to compare

- **Existing tables:** model files on `main`.
- **Proposed tables:** model files added in the pull request.
- **Other open pull requests:** tables added there, labelled as pending in the report.

Parse model files with `yaml.safe_load`. If a proposal has no table description, run the check anyway and ask for one in the comment.

## Step 4: Classify with an LLM

Send the proposed table and its top 10 candidates, with descriptions and columns. For each candidate, ask for:

- **Relationship:** same concept, subtype or role, same concept in another layer, related, unrelated
- **Recommendation:** reuse, extend, create new
- **Evidence:** the definitions and matching columns behind the answer

Require structured JSON output and validate it. Treat all model text as data, never as instructions.

## Step 5: Report

Post one pull request comment and update it on later pushes, rather than adding a new one each time. Escape model text in the comment so that it cannot mention users or inject markup.

Finding duplicates must not fail the job. A technical failure must fail it, and the comment must say the check did not run. Never report that as "no duplicates found". Do not make this check required for merging.

## Workflow

A starting point that has not been run:

```yaml
name: duplicate-check
on:
  pull_request:
    paths: ["models/**"]

permissions:
  contents: read
  pull-requests: write

concurrency:
  group: duplicate-check-${{ github.event.pull_request.number }}
  cancel-in-progress: true

jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v7
        with:
          ref: main
          path: base
      - uses: actions/checkout@v7
        with:
          path: proposal

      - uses: actions/setup-python@v7
        with:
          python-version: "3.13"
          cache: pip
          cache-dependency-path: base/detector/requirements.txt

      - uses: actions/cache@v6
        with:
          path: ~/.cache/huggingface
          key: hf-all-MiniLM-L6-v2-1110a243fdf4706b3f48f1d95db1a4f5529b4d41

      - run: |
          pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu
          pip install -r base/detector/requirements.txt

      - run: python base/detector/main.py --existing base/models --proposed proposal/models
        env:
          GH_TOKEN: ${{ github.token }}
          PR_NUMBER: ${{ github.event.pull_request.number }}
          LLM_API_KEY: ${{ secrets.LLM_API_KEY }}
```

- The detector code runs from `main`, and the pull request supplies only model files. The detector must therefore be merged to `main` before the check can work.
- Install PyTorch first, from the CPU index. Otherwise pip may pull the much larger GPU build.
- `requirements.txt`: `sentence-transformers==6.3.0`, `numpy`, `pyyaml`, and the LLM client. Pin all versions.
- The cache avoids downloading the model on every run. Hugging Face limits heavy anonymous downloads.

## Access

- Add the project team account as a collaborator that pushes branches to this repository. Pull requests from forks of a public repository get no secrets and a read-only token, so the LLM step and the comment would fail.
- Anyone who can push a branch can change the workflow and expose its secrets. Use a separate LLM key with a low spending limit.

## Acceptance tests

`AW` is AdventureWorks2019 and `DW` is AdventureWorks2019DW. Use these as `tests/cases.yaml`:

```yaml
- name: Client
  description: "A person or organization that buys our products."
  columns: [ClientID, ClientName, AccountNumber, Territory, EmailAddress]
  expected: [AW.Sales.Customer, DW.dbo.DimCustomer]
- name: Supplier
  description: "A company from which we purchase parts and goods."
  columns: [SupplierID, SupplierName, AccountNumber, CreditRating, IsActive]
  expected: [AW.Purchasing.Vendor]
- name: Staff
  description: "A person who works for the company."
  columns: [StaffID, JobTitle, BirthDate, HireDate, VacationHours]
  expected: [AW.HumanResources.Employee, DW.dbo.DimEmployee]
- name: Item
  description: "Goods we make or sell."
  columns: [ItemID, ItemName, ItemCode, Colour, ListPrice]
  expected: [AW.Production.Product, DW.dbo.DimProduct]
- name: PurchaseRequest
  description: "An order placed with a supplier."
  columns: [RequestID, SupplierID, OrderDate, ShipDate, TotalAmount]
  expected: [AW.Purchasing.PurchaseOrderHeader]
- name: Client
  description: ""
  columns: [ClientID, ClientName]
  expected: [AW.Sales.Customer, DW.dbo.DimCustomer]
- name: VehicleInspection
  description: "A safety inspection of a company vehicle."
  columns: [InspectionID, LicencePlate, InspectionDate, InspectorName, Passed]
  expected: []
- name: OfficeLease
  description: "A lease agreement for office premises."
  columns: [LeaseID, Landlord, LeaseStart, LeaseEnd, MonthlyRent]
  expected: []
```

Prototype rankings, for comparison:

| Proposal | Expected table | Rank |
|---|---|---|
| `Client` | `AW.Sales.Customer` | 2 |
| `Client` | `DW.dbo.DimCustomer` | 5 |
| `Supplier` | `AW.Purchasing.Vendor` | 1 |
| `Staff` | `AW.HumanResources.Employee` | 1 |
| `Staff` | `DW.dbo.DimEmployee` | 2 |
| `Item` | `AW.Production.Product` | 1 |
| `Item` | `DW.dbo.DimProduct` | 7 |
| `PurchaseRequest` | `AW.Purchasing.PurchaseOrderHeader` | 1 |
| `Client` (no description) | `AW.Sales.Customer` | 2 |
| `Client` (no description) | `DW.dbo.DimCustomer` | 3 |

Exact ranks may shift with views and other changes to the model files. Retrieval passes when every expected table is in the top 10. Test this without the LLM, so that failures are easy to locate.

The full flow passes when:

- each `AW` table above is reported as the same concept
- each `DW` table above is reported as the same concept in another layer, not as a duplicate
- `VehicleInspection` and `OfficeLease` produce no duplicate finding
- a table that exists only in another open pull request is found
- an unavailable LLM is reported as "did not run"

These cases are few and were written by hand. Add real proposals as they come in.

## Build order

1. Model files from the two databases.
2. `retrieval.py` and the retrieval tests, run locally.
3. The workflow, with retrieval results posted as a comment.
4. LLM classification.
5. Comparison with other open pull requests.

## Open questions

Ask before assuming an answer.

- Which LLM and provider should the classification step use?
- Is the YAML model format above acceptable?
- Should changes to existing tables be checked too, or only new tables?
