# Data Classification From a Catalog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pull requests warn the data architect (DA) about personal and sensitive data, using a file-based catalog instead of a `classification` field in the models.

**Architecture:** A one-time dump of the SQL Server data dictionary is tagged by a script and committed to the models repository. `tools/privacy.py` looks up existing columns exactly, and new columns get an AI prediction helped by name patterns and embedding neighbours. The results are warnings in the AI review comment.

**Tech Stack:** Python 3.12, PyYAML, numpy, sentence-transformers (already pinned in `requirements-similar.txt`), pytest, GitHub Actions. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-28-data-classification-from-catalog-design.md` (read it too).

## Global Constraints

- Privacy results never change the `ai-review` verdict, conclusion or failure count.
- A missing catalog, failed search or missing answer shows **Not assessed**, never "no personal data".
- Checks read `catalog/columns.json` from `main` (the workflow checkout), never from the pull request.
- Levels, lowest first: `Public`, `Internal`, `Confidential`, `Restricted`.
- Categories: `Identity`, `Contact`, `GovernmentID`, `Credential`, `PaymentCard`, `Compensation`, `Demographic`, `Health`, `FreeText`, `Online`.
- Embeddings use `similar.MODEL` at `similar.REVISION`, through `similar.default_embedder()`.
- Rules are defined only in `standards/rules.yaml`; regenerate `standards/RULES.md` with `python -m tools.rules_md`.
- Run tests with `.venv/Scripts/python -m pytest -q`.
- Work on branch `feat/catalog-classification`; commit after each task. Every release goes through a pull request and `docs/releasing.md`.

## Review Focus

- Column names containing dots (`Name.First` in `vJobCandidate`) must match; keys are kept as five parts, never one dotted string (Task 2).
- Case differences between catalog and model names must still match (Task 2).
- A truncated or malformed `columns.json` must give "Not assessed", with the review still completing (Tasks 2, 5).
- A renamed table or column must be looked up under its old name, not predicted as new (Task 4).
- An override naming a column that is no longer in the export must stop the tag script, not be dropped silently (Task 3).

---

### Task 1: Policy and name patterns

**Files:**
- Create: `standards/data-classification-policy.md` (the spec's appendix, verbatim)
- Create: `standards/data-classification-patterns.yaml`
- Create: `tools/classification.py`
- Test: `tests/test_classification.py`

**Interfaces — Produces:**
- `LEVELS: tuple[str, ...]`, `CATEGORIES: tuple[str, ...]`
- `load_patterns(path: Path = PATTERNS) -> dict`
- `classify_name(schema: str, table: str, column: str, patterns: dict) -> tuple[str, str | None] | None` returns (level, category), or None when nothing matches.

The YAML holds `categories: {<Category>: {level, clause, match: [...], not: [...]}}` and `levels: {Public: [...], Confidential: [...]}`. Each entry is a case-insensitive `fnmatch` glob over `schema.table.column`. Where several match, the highest level wins, then the first listed.

| Category (clause, level) | `match` |
|---|---|
| Identity (3.1, Confidential) | `*FirstName`, `*MiddleName`, `*LastName`, `*FullName`, `*ReviewerName`, `*EmergencyContactName`, `*.Name.First`, `*.Name.Middle`, `*.Name.Last` |
| Contact (3.2, Confidential) | `*EmailAddress`, `*.EMail`, `*Phone`, `*PhoneNumber`, `*TelephoneNumber`, `*AddressLine1`, `*AddressLine2`, `*PostalCode`, `*.SpatialLocation`, `*.Person.Address.City`, `*.vAdditionalContactInfo.Street`, `*.vAdditionalContactInfo.City` |
| GovernmentID (3.3, Restricted) | `*NationalID*`, `*TaxID`, `*Passport*`, `*LicenseNumber` |
| Credential (3.4, Restricted) | `*LoginID`, `*PasswordHash`, `*PasswordSalt` |
| PaymentCard (3.5, Restricted) | `*CardNumber`, `*.CreditCard.ExpMonth`, `*.CreditCard.ExpYear`, `*CreditCardApprovalCode` |
| Compensation (3.6, Restricted) | `*.EmployeePayHistory.Rate`, `*BaseRate`, `*PayFrequency`, `*.SalesPerson*.Bonus`, `*.SalesPerson*.CommissionPct`, `*.SalesQuota`, `*SalesAmountQuota` |
| Demographic (3.7, Confidential) | `*BirthDate`, `*.Gender`, `*MaritalStatus`, `*YearlyIncome`, `*TotalChildren`, `*NumberChildrenAtHome`, `*Education`, `*Occupation`, `*HomeOwnerFlag`, `*HouseOwnerFlag`, `*NumberCarsOwned`, `*CommuteDistance` |
| Health (3.8, Restricted) | `*SickLeaveHours`, `*Medical*`, `*Disability*` |
| FreeText (3.9, Confidential) | `*.Resume`, `*AdditionalContactInfo`, `*.Person.Demographics`, `*.vIndividualCustomer.Demographics`, `*SpecialInstructions`, `*.SalesOrderHeader.Comment`, `*.ProductReview.Comments`, `*EmployeePhoto` |
| Online (3.10, Confidential) | `*IpAddress*`, `*DatabaseUser`, `*.ErrorLog.UserName`, `*DeviceID`, `*CookieID` |

`not` globs: Contact excludes `Purchasing.vVendorWithAddresses.*`, `Sales.vStoreWithAddresses.*`, `dbo.DimReseller.AddressLine*`. `levels`: Public = `*.Product.Name`, `*ProductName`, `*ListPrice`, `*.ProductDescription.Description`; Confidential = `*StandardCost`, `*CreditRating`.

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2:** Run `pytest tests/test_classification.py -q`. Expected: import error.
- [ ] **Step 3:** Write the policy, the YAML and `tools/classification.py`.
- [ ] **Step 4:** Run the same command. Expected: all pass.
- [ ] **Step 5:** Commit, including the spec and this plan: `feat: add the data classification policy and name patterns`.

### Task 2: Catalog module

**Files:** Create `tools/catalog.py`; Test `tests/test_catalog.py`

**Interfaces — Produces:**
- `FILE = "catalog/columns.json"`
- `class CatalogError(Exception)`
- `key(service, database, schema, table, column) -> tuple[str, ...]` (casefolded)
- `class Catalog` with `exported_at: str`, `lookup(k: tuple) -> dict | None`, `neighbours(columns: list[dict], embed=None, limit: int = 10) -> dict[str, list[dict]]`
- `load(root: Path) -> Catalog`; raises `CatalogError` when the file is missing, unreadable or has the wrong shape.

File shape: `{"exported_at": "YYYY-MM-DD", "columns": [{service, database, schema, table, column, type, nullable, description, level, category, decided_by}]}`, `decided_by` in `override | pattern | default`.

`neighbours` takes `[{id, table, column, type, description}]` and embeds `similar._words(table) + " " + similar._words(column) + " " + type + ". " + description` for both sides. It returns catalog entries best first, never the column's own key.

- [ ] **Step 1: Write the failing tests** (a `write(tmp_path, columns)` helper creates the file; `fake_embed` returns unit vectors keyed on the word "Phone"):

```python
def test_lookup_ignores_case_and_keeps_dots(tmp_path):
    write(tmp_path, [entry(table="vJobCandidate", column="Name.First")])
    catalog = load(tmp_path)
    assert catalog.lookup(key("LOCAL-SQLSERVER", "adventureworks2019", "humanresources",
                              "vjobcandidate", "name.first"))["column"] == "Name.First"

@pytest.mark.parametrize("text", ["", "{", "[]", '{"exported_at": "x"}', '{"exported_at": "x", "columns": [{}]}'])
def test_bad_file_is_a_catalog_error(tmp_path, text): ...   # pytest.raises(CatalogError)

def test_missing_file_is_a_catalog_error(tmp_path): ...

def test_neighbours_rank_similar_columns_first(tmp_path): ...
    # catalog: Phone, OrderDate. Query "MobilePhone" -> result[id][0]["column"] == "Phone"
```

- [ ] **Step 2:** Run `pytest tests/test_catalog.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: read the file-based data catalog`.

### Task 3: Export and tag scripts

**Files:** Create `tools/catalog_export.py`, `tools/catalog_tag.py`; Test `tests/test_catalog_export.py`, `tests/test_catalog_tag.py`

**Interfaces:**
- Consumes: `classify_name`, `load_patterns` (Task 1); the file shape (Task 2); `tools.extract.catalog.read(server, database) -> dict`, `tools.extract.build.type_text(type, max_length, precision, scale)` and `SERVICE`; `tools/extract/databases.yaml`.
- `catalog_export.export(catalogs: list[dict], today: str) -> dict` takes what `catalog.read` returns and gives `{"exported_at", "columns"}` without `level`, `category` or `decided_by`. A missing description becomes `""`.
- `catalog_tag.tag(export: dict, overrides: list[dict], patterns: dict) -> dict`; raises `ValueError` naming each override that matches no column.
- Commands: `python -m tools.catalog_export [SERVER]` (default `localhost`) writes `catalog/export.json`; `python -m tools.catalog_tag` writes `catalog/columns.json`. Both work in `paths.models_root()`. An `ExtractError` prints its message, exits 1 and writes nothing.
- Override entry: `{service, database, schema, table, column, level, category (may be null), reason}`.

Every database is read before anything is written.

- [ ] **Step 1: Write the failing tests** (no SQL Server: fake the dicts, as `tests/test_extract.py` does)

```python
def test_export_has_one_entry_per_column_with_full_type():
    out = export([catalog("AdventureWorks2019", columns=[col("FirstName", "nvarchar", 100),
                                                         col("Name.First", "nvarchar", 60)])], "2026-12-28")
    assert [(c["column"], c["type"]) for c in out["columns"]] == [
        ("FirstName", "nvarchar(50)"), ("Name.First", "nvarchar(30)")]
    assert {c["service"] for c in out["columns"]} == {"local-sqlserver"}
    assert all(c["description"] == "" and "level" not in c for c in out["columns"])

def test_export_of_a_database_with_no_tables_is_an_error(): ...   # ValueError
def test_failed_read_writes_nothing(tmp_path): ...                # second database raises ExtractError

def test_override_beats_pattern_beats_default():
    out = tag(EXPORT, [override(column="FirstName", level="Internal", category=None)], PATTERNS)
    assert [(c["level"], c["category"], c["decided_by"]) for c in out["columns"]] == [
        ("Internal", None, "override"),                  # FirstName
        ("Confidential", "Identity", "pattern"),         # LastName
        ("Internal", None, "default")]                   # ShiftID

def test_override_for_a_column_not_in_the_export_fails():
    with pytest.raises(ValueError, match="Gone"):
        tag(EXPORT, [override(column="Gone")], PATTERNS)

def test_override_with_unknown_level_or_no_reason_fails(): ...   # ValueError
```

- [ ] **Step 2:** Run both test files. Expected: FAIL.
- [ ] **Step 3:** Implement. Sort columns by key so re-runs give stable diffs.
- [ ] **Step 4:** Run again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: export and tag the data catalog`.

### Task 4: Privacy assessment

**Files:** Create `tools/privacy.py`; Test `tests/test_privacy.py`

**Interfaces:**
- Consumes: Tasks 1 and 2; `layout.load_models` output (`{path: model}`).
- `touched_columns(base: dict, head: dict) -> list[dict]` with `{id, kind, schema, table, column, type, description, key, old_key}`; `kind` in `new | changed | renamed | dropped`. Columns match by attribute id, tables by object id. A column is listed when its attribute differs (ignoring `classification`) or its full name changed.
- `assess(touched: list[dict], catalog: Catalog | None, patterns: dict) -> list[dict]` adds `source, level, category, pattern` where `source` in `catalog | catalog-old-name | unmatched | predicted-pending | not-assessed` and `pattern` is the `classify_name` result.
- `add_predictions(flags: list[dict], raw) -> list[dict]`: a `predicted-pending` flag becomes `predicted` (with `level, category, clause, reason`) if `raw["privacy"]` has a valid entry for its id, else `not-assessed`.
- `needs_label(flags) -> bool`: any flag with a category (predicted or pattern), level `Restricted`, or source `not-assessed`.
- `section(flags: list[dict], exported_at: str) -> str`
- `record(flags) -> list[dict]`: `{id, source, level, category}` only.

`decided_by: default` gives `unmatched`. New columns are `predicted-pending`; an existing column absent from the catalog is `not-assessed`; with `catalog=None` every existing column is `not-assessed`. Section headings per source: **Catalog says**, **Catalog says (old name)**: reapply after deployment, **Predicted**, **Not assessed**, **No pattern matched** (not reviewed by a DA; one line listing the names). All names and AI text pass through `review._safe` (move it to `tools/textsafe.py` as `safe` to avoid an import cycle). Cap the section at 15000 characters and say how many columns were left out.

- [ ] **Step 1: Write the failing tests**

```python
def test_renamed_column_and_table_use_the_old_name():
    [flag] = assess(touched_columns(BASE, renamed(HEAD)), CATALOG, PATTERNS)
    assert flag["kind"] == "renamed" and flag["source"] == "catalog-old-name"
    assert flag["category"] == "Identity"

def test_new_column_waits_for_a_prediction_and_keeps_its_name_match():
    [flag] = assess(touched_columns(BASE, with_column("HomePhone")), CATALOG, PATTERNS)
    assert (flag["source"], flag["pattern"]) == ("predicted-pending", ("Confidential", "Contact"))

@pytest.mark.parametrize("raw", [None, {}, {"privacy": "x"}, {"privacy": [{"column": "other"}]},
                                 {"privacy": [{"column": NEW_ID, "category": "Nope", "level": "Internal"}]}])
def test_missing_or_bad_prediction_is_not_assessed(raw): ...

def test_no_catalog_means_not_assessed(): ...
def test_classification_only_edit_touches_no_column(): ...
def test_label_needed_for_personal_restricted_or_not_assessed_only(): ...
def test_section_says_not_assessed_and_export_date(): ...
def test_section_neutralises_mentions_and_links_in_reasons(): ...
```

- [ ] **Step 2:** Run `pytest tests/test_privacy.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run it and `tests/test_review.py`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: assess the personal data a change touches`.

### Task 5: AI review, comment, check title and routing

**Files:** Modify `tools/review.py`, `authoring/skills/model-review/SKILL.md`; Test `tests/test_review.py`

**Interfaces:**
- Consumes: Task 4; `catalog.load(paths.models_root())`.
- `SCHEMA` gains required `privacy`: array of `{column, category (CATEGORIES + "none"), level (LEVELS), clause, reason}`; `"none"` is stored as `None`.
- `prompt_for` appends sections `DATA CLASSIFICATION POLICY` and `NEW COLUMNS` (numbered lines: id, table, name, type, description, name-pattern match, neighbours with level and category), only when there are new columns.
- `comment(..., privacy_text: str = "")` puts it directly under `## AI review`; `_data(..., privacy: list)` adds key `privacy`.
- `routing.json` gains `"privacy": bool`.
- Check title gains ` · privacy: N to check` (N = flags that make `needs_label` true) when N > 0.

`finish` computes flags for statuses `review` and `too_large`, whether or not the model answered. `CatalogError` or `similar.SearchError` from the privacy part is caught there and never changes the review status; neighbours are then omitted. If the neighbour text would exceed `LIMIT`, drop neighbours first. SKILL.md step: answer for every column under NEW COLUMNS, cite the clause, never put privacy in `findings`.

- [ ] **Step 1: Write the failing tests**, using the existing `model()` and repo helpers:

```python
def test_privacy_never_changes_the_verdict(...):
    # same change, raw with privacy "Restricted" vs without: equal conclusion and routing["failures"]
def test_privacy_section_is_above_the_verdict(): ...
    # text.index("### Privacy") < text.index("**Recommended.**"); lines 1 and 2 are still the markers
def test_review_that_did_not_run_still_shows_lookups(...): ...
def test_broken_catalog_still_completes_the_review(...):
    # conclusion "success", "Not assessed" in comment, routing["privacy"] is True
def test_prompt_lists_new_columns_with_the_policy(...): ...
```

- [ ] **Step 2:** Run `pytest tests/test_review.py -q`. Expected: new tests FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: warn about personal data in the AI review`.

### Task 6: Decision log

**Files:** Modify `tools/decisions.py`; Test `tests/test_decisions.py`

**Interfaces:** `record(...)` returns a new key `privacy`: `ai_state(...)["privacy"]` when the reviewed head is the merged or closed one, else `[]`. Comments without the key give `[]`.

- [ ] **Step 1:** Write `test_entry_records_the_privacy_flags_the_da_saw`, `test_flags_of_an_older_commit_are_not_recorded` and `test_old_comment_without_privacy_still_logs`.
- [ ] **Step 2:** Run `pytest tests/test_decisions.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `pytest tests/test_decisions.py tests/test_metrics.py tests/test_activity.py -q`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: log the privacy flags`.

### Task 7: Stop requiring `classification` (release 1 of 3)

**Files:** Modify `platforms/sqlserver/schema.json` (drop it from `required`, keep the property), `standards/rules.yaml` (delete C-01), `standards/RULES.md` (regenerate), `tools/checks.py` (delete `personal_information`), `tools/extract/build.py`, `tools/erd_edit.py`, `tools/erd_assets/editor.js`, `authoring/skills/model-change/SKILL.md`, `docs/faq.md`, `docs/system-design.md`, `docs/user-guide-team.md`, `docs/erd-editor.md`, `docs/adding-a-platform.md`
**Test:** `tests/test_validate.py`, `test_standards.py`, `test_extract.py`, `test_erd_edit.py`, `test_erd_editor_js.py`, `test_erd_server.py`, `test_erd_session.py`

- [ ] **Step 1:** Change the tests first: a model without `classification` is valid; one with a bad value is still reported; extracted and editor-added attributes have no `classification` key; an editor edit keeps an existing value; `column.classification` is gone from the editor field cases; remove the C-01 cases.
- [ ] **Step 2:** Run `pytest -q`. Expected: the changed tests FAIL.
- [ ] **Step 3:** Make the code changes. In the docs, describe the catalog where classification or C-01 is mentioned (`git grep -nE "classification|C-01"`), and add the three catalog tools to `docs/system-design.md`.
- [ ] **Step 4:** Run `pytest -q`. Expected: all pass (if `test_system_design_page.py` fails, update `docs/system-design.html` to match).
- [ ] **Step 5:** Commit `feat: take classification out of the rules and tools`.
- [ ] **Step 6:** Open the app pull request. It changes `standards/` and `platforms/`, so say so. After merge, tag and note the sha per `docs/releasing.md`. **Ask before pushing, merging or tagging.**

### Task 8: Models repository rollout

**Files** (in the models repository, `D:\projects\dmc-da`): Create `catalog/export.json`, `catalog/overrides.yaml` (`[]`), `catalog/columns.json`; Modify `.github/workflows/review.yml`, `app.pin`

- [ ] **Step 1:** On a machine with both databases and the extraction requirements (`requirements-extract.txt`), run `python -m tools.catalog_export`. Read-only.
- [ ] **Step 2:** Run `catalog_tag`. Spot-check `Person.Person.LastName`, `Sales.CreditCard.CardNumber`, `Production.Product.Name`, and that a column of every model file is found by `lookup`.
- [ ] **Step 3:** In `review.yml`, step "Post the comment and route the pull request", after the head check: add label `privacy:review` when `jq .privacy routing.json` is true, else delete it.
- [ ] **Step 4:** Open the catalog and workflow pull request, then the `app.pin` pull request. A DA approves both; run `repo-tests` first. **Ask before pushing.**
- [ ] **Step 5:** Verify with a test pull request adding `HomePhone` to a table: Privacy section shows **Predicted**, the label is set, the check title counts it, the Telegram message carries the title, and the conclusion is unaffected. Close it and confirm the decision log line has `privacy`.

The Telegram message needs no change: it already includes the check title.

### Task 9: Remove the field (releases 2 and 3)

**Files:** Create `tools/strip_classification.py`, `tests/test_strip_classification.py`; later modify `platforms/sqlserver/schema.json` and `tests/fixtures/models/**`

**Interfaces:** `strip(text: str) -> str` removes attribute-level `classification:` lines and nothing else; `python -m tools.strip_classification` applies it to every model file under `models_root()`.

- [ ] **Step 1:** Test: two classification lines removed, every other byte identical (CRLF included), a description containing the word "classification:" untouched.
- [ ] **Step 2:** Run it (FAIL), implement, run it (PASS), commit and release with release 1 if possible, so the pin already has the tool.
- [ ] **Step 3:** Models pull request: run the tool. Expect `model-schema` and `standards` green and `ai-review` "too large"; a DA merges with `/decision approve-with-exceptions`. **Ask before pushing.**
- [ ] **Step 4:** After that merge, in the app: remove the `classification` property from the schema, run the tool over `tests/fixtures/models`, update `test_validate.py` to expect the field rejected, and drop the "ignoring `classification`" case in `tools/privacy.py`. Run `pytest -q`; expected: all pass.
- [ ] **Step 5:** Commit `feat: reject classification in model files`, release, and move `app.pin`.
