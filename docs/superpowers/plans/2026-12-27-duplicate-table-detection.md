# Duplicate Table Detection Implementation Plan

**Status (checked 2026-12-27):** Built (v0.12.0). Checkboxes below were not ticked during the work.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The AI review finds a new table that repeats a concept another table of the same model already holds.

**Architecture:** `tools/similar.py` embeds the model's tables in memory and returns the top candidates for each new table. `tools.review` puts them in the existing single model call; the model classifies each candidate and code turns "same concept" into the rule finding. The assistant runs the same search while drafting.

**Tech Stack:** Python 3.12, numpy, sentence-transformers with CPU-only PyTorch, PyYAML, pytest.

**Spec:** `docs/superpowers/specs/2026-12-27-duplicate-table-detection-design.md`. Retrieval code: `docs/duplicate-detection-in-memory-brief.md`, "Step 2".

## Global Constraints

- POC. New tables only, compared within their own model (`layout.model_dir`). No views.
- Model `sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, CPU.
- Top 10 candidates, no score cut-off.
- New = object id not in the base commit.
- Relationship values, verbatim: `same concept`, `subtype or role`, `same concept in another layer`, `related`, `unrelated`. Recommendation values: `reuse`, `extend`, `create new`.
- Rule `M-01`, severity `blocking`, enforcement `ai`, scope `change`.
- Retrieval failure never reads as "no duplicates".
- `tools.review finish` runs without sentence-transformers installed.
- One model call. No new API key or comment.
- All table text enters the prompt numbered and leaves through `review._safe`.
- Branch `feat/duplicate-tables` from `main`. First commit: the spec, this plan and the brief only. Tests: `.venv/Scripts/python -m pytest -q` from the repository root.

## Review Focus

- The model skips a new table in its answer: no verdict, not "recommended" (Task 3).
- The sentence-transformers import or model download fails: the comment says new tables were not checked (Task 3).
- Two new tables in one change that duplicate each other: each is the other's candidate (Task 1).
- A `Justification:` line written for a dropped column: it must not release a duplicate (Task 3).
- A new table with no description and only an id column: still searched, comment asks for a description (Tasks 1 and 3).

---

### Task 1: Retrieval

**Files:**
- Create: `tools/similar.py`, `requirements-similar.txt`, `tests/test_similar.py`, `tests/test_similar_model.py`
- Modify: `requirements.txt` (pin `numpy`), `.github/workflows/tool-tests.yml`

**Interfaces:**
- Produces:
  - `similar.tables(models: dict[str, dict]) -> dict[str, list[dict]]`: model folder to `{id, name, description, path, columns: [{name, type, description}]}`, tables only; input is `layout.load_models(...)`
  - `similar.new_tables(base: dict, head: dict) -> list[dict]`
  - `similar.candidates(base: dict, head: dict, embed=None, limit=10) -> dict[str, list[dict]]`: new table id to ranked candidates, each a table dict plus `rank` and `signals`. Existing tables are the base's tables of the same folder plus the other new ones
  - `similar.SearchError(Exception)`: raised for any failure to load or run the embedder
  - `embed`: `Callable[[list[str]], numpy.ndarray]` returning normalized rows; default loads the pinned model on first use

`name` is `physical.name`. `sentence_transformers` is imported only inside the default embedder.

- [ ] **Step 1: Failing tests** in `tests/test_similar.py`, with a fake embedder (bag of lower-cased words, normalized):

```python
def fake(texts):
    vocabulary = sorted({w for t in texts for w in re.findall(r"[a-z]+", t.lower())} | VOCABULARY)
    ...  # one row per text, unit length


def test_candidates_come_from_the_same_model_only():
    found = similar.candidates(base, head_with("models/p/A", "Client"), fake)
    assert {c["path"].rsplit("/", 1)[0] for c in found[CLIENT]} == {"models/p/A"}

def test_two_new_tables_are_compared_with_each_other():
    found = similar.candidates(base, head_with_two_new, fake)
    assert B_ID in ids(found[A_ID]) and A_ID in ids(found[B_ID]) and A_ID not in ids(found[A_ID])

def test_a_renamed_table_and_a_view_are_not_new():
    assert similar.new_tables(base, head_renamed_same_id_plus_view) == []

def test_a_table_without_description_or_useful_columns_is_still_searched():
    assert similar.candidates(base, head_bare, fake)[BARE_ID]

def test_no_new_table_never_loads_the_embedder():
    assert similar.candidates(base, base, embed=explode) == {}

def test_an_embedder_failure_is_a_search_error():
    with pytest.raises(similar.SearchError):
        similar.candidates(base, head, embed=explode)
```

`VOCABULARY` may be empty; fix the row width to a hashed size (for example 256) so separate calls line up.

- [ ] **Step 2: Run** `pytest tests/test_similar.py -q`. Expected: FAIL, no module.
- [ ] **Step 3: Implement** from the brief's Step 2 code (`words`, three signals, reciprocal rank fusion with 60, `GENERIC = {"rowguid", "ModifiedDate"}`).
- [ ] **Step 4: Dependencies.** `requirements-similar.txt`: `sentence-transformers==6.3.0`. PyTorch is installed first: `pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu`. These versions come from the brief and are unchecked: confirm they exist and use the nearest released ones if not.
- [ ] **Step 5: Acceptance tests** in `tests/test_similar_model.py`, starting with `pytest.importorskip("sentence_transformers")`. Base = `tests/fixtures/models`; each case adds one synthetic table to one model. Assert every expected id is in the top 10:

| Model | Proposal | Columns | Expected |
|---|---|---|---|
| AW2019 | Client ("A person or organization that buys our products.") | ClientID, ClientName, AccountNumber, Territory, EmailAddress | Sales.Customer |
| AW2019 | Client (no description) | ClientID, ClientName | Sales.Customer |
| AW2019 | Supplier ("A company from which we purchase parts and goods.") | SupplierID, SupplierName, AccountNumber, CreditRating, IsActive | Purchasing.Vendor |
| AW2019 | Staff ("A person who works for the company.") | StaffID, JobTitle, BirthDate, HireDate, VacationHours | HumanResources.Employee |
| AW2019 | Item ("Goods we make or sell.") | ItemID, ItemName, ItemCode, Colour, ListPrice | Production.Product |
| AW2019 | PurchaseRequest ("An order placed with a supplier.") | RequestID, SupplierID, OrderDate, ShipDate, TotalAmount | Purchasing.PurchaseOrderHeader |
| DW | the Client, Staff and Item cases above | same | dbo.DimCustomer, dbo.DimEmployee, dbo.DimProduct |

After they pass, without changing `similar.py`, add three cases not in the brief (Depot → Production.Location, Courier → Purchasing.ShipMethod, Bin → Production.ProductInventory) and record the result in the pull request whether they pass or not.

- [ ] **Step 6: CI.** `tool-tests.yml` installs torch and `requirements-similar.txt` before pytest.
- [ ] **Step 7: Run** the full suite with the libraries installed. Expected: PASS, no skips in `test_similar_model.py`.
- [ ] **Step 8: Commit** `feat: find tables similar to a new table`.

### Task 2: The rule

**Files:**
- Modify: `standards/rules.yaml`, `standards/RULES.md` (generated)
- Test: `tests/test_standards.py`

- [ ] **Step 1: Failing test**

```python
def test_duplicate_tables_are_a_blocking_rule_judged_by_the_ai():
    rule = next(r for r in RULES if r["id"] == "M-01")
    assert (rule["severity"], rule["enforcement"], rule["scope"]) == ("blocking", "ai", "change")
```

- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Add the rule.** Title `No duplicate concepts`. Statement: "A new table does not repeat a concept another table of the same model already holds, unless the pull request justifies it on a line starting Justification: that names the new table." Rationale: "Two tables for one concept drift apart and break integration." Source `Integration principle`. Good example: "a new attribute added to Customer"; bad: "Client created beside Customer". Regenerate with `python -m tools.rules_md`.
- [ ] **Step 4: Run** the full suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add the duplicate-concept rule`.

### Task 3: The review uses the candidates

**Files:**
- Modify: `tools/review.py`, `authoring/skills/model-review/SKILL.md`
- Test: `tests/test_review.py`

**Interfaces:**
- Consumes: Task 1, rule `M-01`.
- Produces:
  - `build_prompt(..., similar_tables: str = "")`: section `SIMILAR TABLES`, numbered
  - `SCHEMA` gains required `similar`: array of `{table, candidate, relationship, recommendation, evidence}` (table ids; enums as in Global Constraints)
  - `review.judgements(raw, base_models: dict, head_models: dict) -> list[dict]`: keeps rows whose `table` is new and `candidate` is another table of its model. Raises `ReviewError` if a new table that has other tables in its model has no row
  - `review.duplicate_findings(rows, head_texts, body, rule) -> list[dict]`: one validator-style finding per new table with a `same concept` row and no `Justification:` line containing its physical name
  - `review.similar_section(rows, head_models, body) -> str`
  - `comment(..., similar: str = "")`

- [ ] **Step 1: Failing tests**

```python
def test_same_concept_blocks_even_if_the_model_reported_no_finding():
    result, comment = finish(raw(similar=[row("same concept")]))
    assert result["verdict"] == "not_recommended" and [f["rule"] for f in result["findings"]] == ["M-01"]

@pytest.mark.parametrize("body, blocked", [
    ("Justification: Client is kept apart for the legacy feed.", False),
    ("Justification: the old column is unused.", True),
    ("<!-- Justification: Client -->", True)])
def test_only_a_justification_that_names_the_table_releases_it(body, blocked): ...

@pytest.mark.parametrize("relationship", ["subtype or role", "same concept in another layer", "related", "unrelated"])
def test_other_relationships_do_not_block(relationship): ...

def test_a_new_table_the_model_skipped_means_no_verdict():
    result, comment = finish(raw(similar=[]))
    assert result is None and "No verdict" in comment

def test_no_raw_output_with_a_new_table_says_duplicates_were_not_checked():
    assert "not checked for duplicates" in finish("")[1]

def test_the_models_own_duplicate_finding_is_replaced_by_codes():
    # raw has an M-01 finding and only "related" rows
    assert finish(...)[0]["findings"] == []

def test_the_section_hides_unrelated_is_inert_and_asks_for_a_description():
    text = review.similar_section([row("related", evidence="@all <b>"), row("unrelated", candidate=OTHER)], head, "")
    assert OTHER not in text and "@all" not in text and "<b>" not in text and "description" in text

def test_prepare_writes_no_prompt_when_the_search_fails(monkeypatch): ...
    # similar.candidates raises SearchError; main(["prepare", ...]) prints "unsearched", exit 0, no prompt.txt

def test_finish_does_not_import_the_embedding_library(monkeypatch):
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    assert finish(raw(similar=[row("related")]))[0]["verdict"] == "recommended"
```

`finish`, `raw` and `row` are test helpers: `finish` commits base and head to a temporary repository (as the `repo` fixture does) and runs `review.main()`.

- [ ] **Step 2: Run** `pytest tests/test_review.py -q`. Expected: new tests FAIL.
- [ ] **Step 3: Implement.** The prompt section lists, per new table, its 10 candidates with id, description and columns. `prepare` catches `SearchError`, prints the reason and writes status `unsearched`, so the existing workflow skips the model call. In `finish`, with no raw output and new tables, the reason is "The review did not run: the duplicate search or the model call failed, so new tables were not checked for duplicates. See the Actions log." The size limit check counts the section; over it, the existing "too large" outcome applies.
- [ ] **Step 4: Skill.** Add `SIMILAR TABLES` to the inputs and a step: classify every candidate of every new table, with evidence from definitions and columns; candidates often are `unrelated`; do not report the duplicate rule as a finding (code does). "two lists" becomes three. Name no rule id.
- [ ] **Step 5: Run** the full suite. Expected: PASS.
- [ ] **Step 6: Commit** `feat: the AI review reports duplicate tables`.

### Task 4: While drafting, and release

**Files:**
- Modify: `tools/similar.py` (command line), `authoring/skills/model-change/SKILL.md`, `docs/releasing.md`, `docs/user-guide-team.md`
- Models repository (`D:\projects\dmc-team`, separate branch and pull request): `.github/workflows/review.yml`, `scripts/bootstrap.sh`, `scripts/bootstrap.ps1`
- Test: `tests/test_similar.py`, `tests/test_skills.py`

**Interfaces:**
- Produces: `python -m tools.similar --model models/<platform>/<Model> --name NAME [--description TEXT] [--columns A,B]`, printing the ranked candidates; exit 1 with "The search did not run: ..." on `SearchError`. It reads the working tree with `preview.working_files`.

- [ ] **Step 1: Failing tests:** `main()` with a fake embedder prints the candidate ids; with a failing one returns 1 and prints "did not run"; `model-change/SKILL.md` contains `python -m tools.similar`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the command and the skill step: run it before designing a new table, tell the member what exists, prefer extending; if creating anyway, put a `Justification:` line naming the table in the pull request.
- [ ] **Step 4: Run** the full suite, expected PASS, and **commit** `feat: the assistant searches for similar tables while drafting`.
- [ ] **Step 5: Models repository.** In the `ai` job after `pip install -r .app/requirements.txt`: if `.app/requirements-similar.txt` exists, install CPU torch and that file, and cache `~/.cache/huggingface` (action pinned by SHA). Keep these steps before the step holding `ANTHROPIC_API_KEY`. Bootstrap installs the same when the file exists. Because of the existence test, this pull request is safe to merge **before** the pin moves, and must be.
- [ ] **Step 6: Release notes** in `releasing.md`: workflow pull request first, then tag and `app.pin`; `standards/` changed. One paragraph in the user guide.
- [ ] **Step 7: Commit** `docs: release steps for duplicate detection`. Then, after the pin move, open a test pull request adding `Sales.Client` and confirm the comment names `Sales.Customer`.
