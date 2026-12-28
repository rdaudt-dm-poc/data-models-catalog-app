# Platform in Object Ids Implementation Plan

**Status (checked 2026-12-27):** Built (v0.5.0). The one-off `tools/migrate_ids.py` was removed afterwards. Checkboxes below were not ticked during the work.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every object, column and relationship id starts with `<platform>.<prefix>.`, where the prefix is declared in the model's `model.yaml` and enforced by the validator.

**Architecture:** A one-off migration tool rewrites ids (and adds `prefix`) in a models checkout; it is run on the test fixtures and the repo's lineage and exceptions data. Then the validator, manifest schema and platform id patterns start enforcing the new format. Namespace depth is per platform: `platform.yaml` `namespace` becomes a list (documentation only, no check reads it).

**Tech Stack:** Python, PyYAML, jsonschema, pytest. Run tests with `.venv/Scripts/python -m pytest -q`.

**Spec:** `docs/superpowers/specs/2026-12-09-platform-in-object-ids-design.md`

## Global Constraints

- Object id: `<platform>.<prefix>.<namespace parts>.<object>`, e.g. `sqlserver.aw2019.person.address`. Column id: object id + `.<column>`. Relationship id: `<platform>.<prefix>.rel.<table>__<target>[__<column>]`. All parts snake_case.
- `model.yaml` has a required `prefix` (snake_case). Two models on the same platform may not share a prefix.
- The validator only requires ids to *start with* `<platform>.<prefix>.`; it never derives or compares ids with physical names (a rename keeps its id).
- No schema segment is assumed: the platform decides the namespace depth.
- Cross-model references stay rejected by the validator (out of scope).
- No dual-format support: after migration only the new format is valid.
- Rules are defined only in `standards/rules.yaml`; do not write rule ids in `authoring/` (`tests/test_skills.py` enforces it).
- The PR that merges this must say it changes `schema/`, `platforms/` and `standards/` (what the checks enforce).

## Review Focus

- A model whose ids use two different first segments: the migration must refuse, not guess a prefix.
- Running the migration twice: the second run must change nothing (ids already start with `<platform>.`).
- An id that starts with the right prefix but the wrong platform (`oracle.aw2019.…` in `models/sqlserver/`): validator error naming the expected start.
- A prefix that is a leading part of another's (`aw` vs `aw2019`): ids of `aw2019` must not satisfy `aw`, and neither collides.
- A manifest with no `prefix`, or an upper-case / dotted one: schema error, and the validator must not raise.
- A relationship id with the right start but `rel` missing is accepted (start-with only); do not add a stricter check.

---

### Task 1: Migration tool `tools/migrate_ids.py`

**Files:**
- Create: `tools/migrate_ids.py`
- Test: `tests/test_migrate_ids.py`

**Interfaces:**
- Produces: `new_id(old: str, platform: str, prefixes: set[str]) -> str` — returns `f"{platform}.{old}"` when `old`'s first dot-segment is in `prefixes` and `old` does not already start with `f"{platform}."`; otherwise returns `old` unchanged.
- Produces: `migrate_models(root: Path) -> dict[str, str]` — rewrites every `.yaml` under `root/models/<platform>/<model>/` in place and returns `{prefix: platform}`. Raises `ValueError` (message names the model folder and the segments found) when a model's ids have more than one first segment, or none. Adds `prefix` as the second key of `model.yaml`, after `platform`.
- Produces: `migrate_data(prefixes: dict[str, str], lineage: Path | None, exceptions: Path | None) -> None` — rewrites ids in lineage JSON (`edges[].from`, `edges[].to`, `consumers[].reads`) and in `exceptions.yaml` (`element`, unless it starts with `*`). Uses `new_id` with each id's own platform looked up by its first segment.
- CLI: `python -m tools.migrate_ids MODELS_ROOT [--lineage FILE ...] [--exceptions FILE]`; `--lineage` may repeat (also used for `tools/extract/synthetic_lineage.json`, same shape).
- Consumes: `tools.extract.build.dump_yaml` for writing (as `tools/migrate_layout.py` does), `tools.layout.MANIFEST`.

Rewritten fields in a model file: `id`, `depends_on[]`, and on `attributes[]` and `relationships[]` the `id`; on relationships also `to`. In `model.yaml`: every id under `subject_areas`.

- [ ] **Step 1: Write failing tests** in `tests/test_migrate_ids.py`, building a tmp models root with one sqlserver model (`models/sqlserver/Db/Sales.Address.yaml`, `Sales.v_x.yaml` with `depends_on`, a relationship, and `model.yaml` with a subject area). Tests: `test_new_id_prepends_platform_once` (`new_id("aw.sales.a","sqlserver",{"aw"}) == "sqlserver.aw.sales.a"`, second call returns the same, unknown first segment unchanged); `test_models_get_platform_in_every_id_field` (object, attribute, relationship id and `to`, `depends_on`, subject areas all start `sqlserver.aw.`; manifest has `prefix: aw` right after `platform`); `test_second_run_changes_nothing` (file bytes equal after two runs); `test_mixed_first_segments_in_a_model_is_refused` (`pytest.raises(ValueError, match="Db")`); `test_lineage_and_exceptions_are_rewritten` (edge from/to, consumer reads, exception element; `"*.rowguid"` untouched).
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_migrate_ids.py -q` — expect FAIL (module missing).
- [ ] **Step 3: Implement** the interfaces above in `tools/migrate_ids.py`. Detect a model's prefix as the single first segment shared by all ids in its object files; for `exceptions.yaml`, read and write with PyYAML but keep the leading comment block (re-prepend lines starting with `#`).
- [ ] **Step 4: Run** the same command — expect PASS.
- [ ] **Step 5: Commit** `feat: migration tool that puts the platform in object ids`.

### Task 2: Apply the new id format to fixtures, data and the extractor

**Files:**
- Modify: `tests/fixtures/models/**` (via the tool), `lineage/lineage.json`, `tools/extract/synthetic_lineage.json`, `standards/exceptions.yaml`
- Modify: `tools/extract/build.py:10,44-65,117-130` (`_object_id`, `_relationships`, `build_manifests`)
- Modify: id expectations in `tests/test_extract.py`, `test_impact.py`, `test_preview.py`, `test_review.py`, `test_routing.py`, `test_standards.py`, `test_validate.py` helpers as needed

**Interfaces:**
- Consumes: Task 1 CLI.
- Produces: `tools.extract.build.PLATFORM = "sqlserver"`; `_object_id(database, schema, name)` returns `f"{PLATFORM}.{PREFIXES[database]}.{snake(schema)}.{snake(name)}"`; relationship ids are `f"{PLATFORM}.{PREFIXES[database]}.rel.…"`; `build_manifests` output includes `"prefix": PREFIXES[database]` as the second key.

- [ ] **Step 1: Update tests first.** In `tests/test_extract.py` change expected ids to the new format (e.g. `sqlserver.aw2019.sales.sales_order_header`, `sqlserver.aw2019.rel.sales_order_header__address__bill_to_address_id`) and assert the manifest has `prefix == "aw2019"`. Update the other test files' literal `aw2019.`/`awdw2019.` ids the same way (search `grep -rn "aw2019\|awdw2019" tests/*.py`).
- [ ] **Step 2: Run** the full suite — expect FAIL in test_extract (and the id-literal tests).
- [ ] **Step 3: Implement** the extractor change above.
- [ ] **Step 4: Migrate data:** `.venv/Scripts/python -m tools.migrate_ids tests/fixtures --lineage lineage/lineage.json --lineage tools/extract/synthetic_lineage.json --exceptions standards/exceptions.yaml` (the fixtures folder must be the root containing `models/`; if the tool's root convention differs, pass `tests/fixtures`). Check `git diff --stat`: only id lines and `prefix:` lines change.
- [ ] **Step 4b: Regenerate** `standards/RULES.md` is unaffected; skip. Run the full suite — expect PASS.
- [ ] **Step 5: Commit** `refactor: ids carry the platform (fixtures, lineage, exceptions, extractor)`.

### Task 3: Validator, manifest schema and id patterns enforce the format

**Files:**
- Modify: `schema/manifest.schema.json` (add required `prefix`)
- Modify: `platforms/sqlserver/schema.json:55` (id pattern)
- Modify: `tools/validate.py` (`_manifest_errors`, `model_errors`)
- Test: `tests/test_validate.py`

**Interfaces:**
- Produces: manifest property `"prefix": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}`, added to `required`. SQL Server `$defs.id` pattern becomes `^sqlserver\.[a-z0-9_]+\.[a-z0-9_]+(\.[a-z0-9_]+)+$` (platform, prefix, schema, object at least). Error texts: `"{path}: id {id} must start with {platform}.{prefix}."` (one per id, in object files and manifest subject areas is not needed — subject-area ids are already checked against the model's objects) and `"{path}: prefix {prefix} is already used by {other_path} on {platform}"`.
- Consumes: Task 2's migrated fixtures; the `files()`/`table()`/`path_of()` helpers in `tests/test_validate.py` need `prefix` in their manifest and `sqlserver.<prefix>.` in their ids (update helpers).

- [ ] **Step 1: Write failing tests** in `tests/test_validate.py`: `test_manifest_without_prefix_is_an_error`; `test_prefix_must_be_lower_snake` (`"AW.2019"`); `test_id_must_start_with_platform_and_prefix` (object id `aw2019.sales.x` in a `sqlserver`/`aw2019` model → error containing `must start with sqlserver.aw2019.`); `test_wrong_platform_in_id_is_an_error` (`oracle.aw2019.sales.x`); `test_attribute_and_relationship_ids_are_checked_too`; `test_two_models_cannot_share_a_prefix_on_one_platform`; `test_prefix_that_is_the_start_of_another_does_not_collide` (`aw` and `aw2019` models both valid); `test_same_prefix_on_different_platforms_is_allowed` only if a second platform dict is passed to `model_errors(files, platforms)` — build one in the test from `Platform(...)` with the same schema.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_validate.py -q` — expect the new tests FAIL.
- [ ] **Step 3: Implement.** Schema edits above. In `model_errors`, after collecting `manifests`, for each model with a valid manifest: check every id declared by files in that folder (track `declared_by_folder: dict[str, list[tuple[path, id]]]` while looping) starts with `f"{platform}.{prefix}."` (note the trailing dot), and track `(platform, prefix) -> path` for the uniqueness error. A model with a missing or invalid manifest skips the start-with check (its schema error is already reported).
- [ ] **Step 4: Run** the full suite — expect PASS, including the migrated fixtures validating cleanly (`tests/test_paths.py` or the fixture-based tests exercise `model_errors` on them).
- [ ] **Step 5: Commit** `feat: ids must start with platform and the model's declared prefix`.

### Task 4: Namespace as a list, docs, skill and guidance

**Files:**
- Modify: `tools/platforms.py:30,47` (`namespace: list[str]`, default `[]`)
- Modify: `platforms/sqlserver/platform.yaml` (`namespace: [schema]`)
- Modify: `docs/adding-a-platform.md` (the `namespace` row and example; add an "Object ids" paragraph), `docs/releasing.md` (note the one-off id migration for the models repository), `authoring/skills/model-change/SKILL.md:60-70` (id table), `platforms/sqlserver/guidance.md` if it states id shape
- Test: `tests/test_platforms.py`, `tests/test_skills.py` (must still pass)

**Interfaces:**
- Produces: `Platform.namespace: list[str]`; a scalar `namespace: schema` in `platform.yaml` is rejected with `ValueError` naming the folder (no dual format).

- [ ] **Step 1: Write failing tests** in `tests/test_platforms.py`: `test_namespace_is_a_list` (sqlserver → `["schema"]`); `test_namespace_defaults_to_empty`; `test_scalar_namespace_is_rejected` (tmp platform folder with `namespace: schema`, `pytest.raises(ValueError, match="namespace")`).
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_platforms.py -q` — expect FAIL.
- [ ] **Step 3: Implement** `_read_platform` change and edit `platforms/sqlserver/platform.yaml`.
- [ ] **Step 4: Docs.** `adding-a-platform.md`: `namespace` is an ordered list of `physical` fields (`[]`, `[schema]`, `[catalog, schema]`), still not read by a check; add the id format and that each platform's `schema.json` sets the id pattern and depth; manifest needs `prefix`. `model-change/SKILL.md`: id table uses `<platform>.<prefix>.<namespace parts>.<object>`, relationship `<platform>.<prefix>.rel.…`, take platform and prefix from the model's `model.yaml`; the example becomes `sqlserver.aw2019.sales.sales_order_header.promo_code`; keep "Rename: keep the ID". `releasing.md`: a short section telling the releaser to run `python -m tools.migrate_ids` on a models checkout before moving the pin, and that the PR must say it changes `schema/`, `platforms/` and `standards/`.
- [ ] **Step 5: Run** the full suite — expect PASS. Commit `docs: namespace is a list; ids carry platform and prefix`.

### Task 5: Dry run on the real models repository (read-only check)

**Files:** none changed in this repo.

- [ ] **Step 1:** Clone `rdaudt-dm-poc/data-models-catalog` to a scratch directory, run `python -m tools.migrate_ids <clone> --lineage <clone>/lineage... --exceptions ...` if those files live there (check where its lineage and exceptions live; they come from this repo's pin, so likely none), then `python -m tools.validate HEAD` against it with `DMC_MODELS_ROOT` set. Expect no errors.
- [ ] **Step 2:** Report the result to the user. Do not push to the models repository: that change and the pin move need the user's go-ahead.
