# Multi-platform models, subject areas, no schema folders: Implementation Plan

**Status (checked 2026-12-27):** Built (v0.3.0). The object id format was changed afterwards by the 2026-12-09 plan. Checkboxes below were not ticked during the work.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The app supports many data platforms/technologies (separate canonical schema, rule applicability and AI guidance each), subject areas as a model-level list of tables, and no schema folders in the models repository, delivered as one cutover (approach A).

**Architecture:** A platform registry (`platforms/<id>/`) supplies each platform's JSON schema, guidance and aliases. Models live at `models/<platform>/<Model>/` with a `model.yaml` manifest (platform, subject areas) and flat table files. The tools stop parsing every file as a table; a new `tools/layout.py` is the one place that knows the layout. Object ids become the identity used by lineage, diff and impact (no `Database.Schema.Name`). `standards/rules.yaml` gains `platforms:` and `platform_params:`. A one-off `tools/migrate_layout.py` converts the fixtures and, later, the models repository.

**Tech Stack:** Python 3, PyYAML, jsonschema (Draft 2020-12), pytest. Run tests with `.venv/Scripts/python -m pytest -q`. Commands in this repo are prefixed with `rtk` (user rule), so `rtk git ...`.

**Spec:** `docs/superpowers/specs/2026-12-06-multi-platform-models-design.md`

## Global Constraints

- One `standards/rules.yaml` is the only definition of a rule; `RULES.md` is regenerated with `python -m tools.rules_md`. Rule IDs are never written in `authoring/` (enforced by `tests/test_skills.py`).
- A platform is the platform/technology pair as one unit (`databricks-lakehouse`, `databricks-lakebase`, `sqlserver`, `azure-sql-mi`). "Databricks" is only an alias that matches both Databricks platforms.
- Fully separate canonical schema per platform: no shared core, no inheritance.
- A rule's `platforms:` defaults to all platforms; per-platform parameters override `params` key by key.
- A model belongs to exactly one platform; a platform has 0..n models.
- Subject areas are declared only in `model.yaml`; rules, checks and governance never read them. A table may be in 0..n areas.
- No schema folders. Layout: `models/<platform-id>/<ModelName>/model.yaml` plus flat `<stem>.yaml` table files. SQL Server stem is `{schema}.{name}`.
- Object ids stay globally unique opaque strings; no cross-model or cross-platform references (a reference whose target is in another model is a validation error).
- Logical-to-physical mapping is 1-to-1: an object and an attribute each carry ONE `description` (top-level field, shared by the logical and physical views), and `classification` stays one attribute-level field. `logical` holds only the optional logical `name`; `logical` and `physical` stay separate blocks. Mapping rules are out of scope.
- OpenMetadata enrichment is fetched later and is never stored in model files: add no fields for it.
- No compatibility code for the old `models/<Database>/<Schema>/` layout anywhere except `tools/migrate_layout.py`.
- Governance (`config/people.yaml`, decision tools) is unchanged.
- A change to `standards/`, `schema/`, `platforms/`, `lineage/` or `config/people.yaml` is called out in its pull request.

## Review Focus

1. Two schemas in one SQL Server model with the same table name (`Sales.Address`, `Person.Address`) must not collide: distinct files, and a file whose name differs from the platform's stem template is a model-schema error. (Task 3)
2. A manifest that lists an id that no table in that model has, lists an id twice in one area, or names an unknown platform / a platform that differs from its folder fails model-schema with a message, never a traceback. A table in no area and a table in two areas are both valid. (Task 3)
3. A PR that edits only `model.yaml` (a subject-area change) produces no rule findings, no impact entries, and a `change:other` label; `model.yaml` is never parsed as a table by classify, impact, routing, preview or review. (Task 3, Task 4)
4. A physical-only table (no `logical`) passes validation, still gets D-01 (it must have a description), and crashes no check; only the logical-name rule skips it. (Task 5)
5. "Databricks" alone resolves to two platforms (the assistant must ask); "lakehouse in Databricks" resolves to one; an empty or unknown request resolves to none. (Task 1)

---

## File Structure

| Path | Responsibility |
|---|---|
| `platforms/<id>/platform.yaml`, `schema.json`, `guidance.md` | One platform's definition (new; `sqlserver` ships) |
| `tools/platforms.py` | Load the registry, resolve aliases, CLI for the assistant (new) |
| `tools/layout.py` | The only code that knows paths and manifests (new) |
| `schema/manifest.schema.json` | Shape of `model.yaml` (new); `schema/model.schema.json` moves to `platforms/sqlserver/schema.json` |
| `tools/migrate_layout.py` | One-off old-layout to new-layout conversion (new) |
| `tools/validate.py`, `check_parse.py`, `diff_classify.py`, `impact.py`, `erd.py`, `standards.py`, `routing.py`, `preview.py`, `review.py`, `rules_md.py`, `pin_review.py` | Modified |
| `tools/extract/*` | Writes the new layout (modified) |
| `standards/rules.yaml`, `standards/RULES.md` | `platforms`, `platform_params` (modified) |
| `authoring/*`, `CLAUDE.md`, `docs/*` | Guidance and docs (modified) |
| `tests/fixtures/models/**` | Migrated sample models |

---

### Task 1: Platform registry and alias resolution

**Files:**
- Create: `tools/platforms.py`, `tests/test_platforms.py`, `tests/fixtures/platforms/acme-one/{platform.yaml,schema.json,guidance.md}`, `tests/fixtures/platforms/acme-two/...`, `tests/fixtures/platforms/docdb/...`
- Test fixtures: `acme-one` and `acme-two` both carry alias `acme` and each one exclusive alias (`one`, `two`); `docdb` has no namespace.

**Interfaces:**
- Produces:
  ```python
  PLATFORMS_DIR: Path          # APP_ROOT / "platforms"
  @dataclass(frozen=True)
  class Platform:
      id: str; name: str; aliases: tuple[str, ...]
      namespace: str | None    # physical field holding the platform's schema-like concept, e.g. "schema"; None when it has none
      file_stem: str           # template over physical fields, default "{name}"
      schema: dict             # parsed schema.json
      guidance: str            # guidance.md text
  def load_platforms(directory: Path = PLATFORMS_DIR) -> dict[str, Platform]   # keyed by id; id must equal folder name
  def resolve(text: str, platforms: dict[str, Platform]) -> list[str]          # sorted ids
  ```
  CLI: `python -m tools.platforms list|resolve TEXT|guidance ID` prints JSON (`list`, `resolve` → `{"matches": [...]}`) or the guidance text.

- [ ] **Step 1: Write failing tests** in `tests/test_platforms.py`, using `tests/fixtures/platforms`:
  - `test_load_platforms_reads_every_folder`: ids `{"acme-one","acme-two","docdb"}`; `docdb.namespace is None`; `docdb.file_stem == "{name}"`.
  - `test_a_folder_whose_name_differs_from_its_id_is_rejected` (tmp dir copy; `ValueError` naming the folder).
  - `test_resolve_returns_every_platform_for_a_shared_alias`: `resolve("add data to Acme", p) == ["acme-one", "acme-two"]`.
  - `test_resolve_prefers_the_exclusive_alias`: `resolve("acme one tables", p) == ["acme-one"]`.
  - `test_resolve_is_case_insensitive_and_whole_word`: `resolve("ACMEWARE", p) == []`.
  - `test_resolve_unknown_or_empty_is_empty`: `[]` for `""` and `"oracle"`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_platforms.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `tools/platforms.py` per the interface. Resolution rule: a platform matches when its id, `name` or any alias occurs as a whole word (case-insensitive, hyphens in ids matched literally). If any matched platform matched through a term no other loaded platform has, return only those platforms; otherwise return all matches.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Add the CLI** (`main() -> int`) and a test `test_cli_resolve_prints_json` using `subprocess` with `-m tools.platforms resolve "acme"` against the real registry once Task 3 adds it; until then test `main(["resolve", ...])` by giving `main` an optional `argv` and `directory` parameter (`main(argv=None, directory=PLATFORMS_DIR)`).
- [ ] **Step 6: Commit** `rtk git add tools/platforms.py tests/ && rtk git commit -m "feat: platform registry with alias resolution"` (with the attribution trailers from the session reminder).

---

### Task 2: Layout module and migration script (pure functions)

**Files:**
- Create: `tools/layout.py`, `tools/migrate_layout.py`, `tests/test_layout.py`, `tests/test_migrate_layout.py`

**Interfaces:**
- Consumes: `tools.platforms.Platform`.
- Produces:
  ```python
  # tools/layout.py
  MANIFEST = "model.yaml"
  def is_manifest(path: str) -> bool                      # basename == model.yaml under models/<p>/<m>/
  def platform_of(path: str) -> str | None                # "models/<p>/<m>/x.yaml" -> "<p>"; None if the path is not at that depth
  def model_dir(path: str) -> str | None                  # "models/<p>/<m>"
  def table_files(files: dict[str, str]) -> dict[str, str]        # files minus manifests
  def load_models(files: dict[str, str]) -> dict[str, dict]       # path -> parsed table, manifests excluded
  def load_manifests(files: dict[str, str]) -> dict[str, dict]    # model_dir -> parsed manifest
  def file_stem(platform: Platform, model: dict) -> str           # platform.file_stem.format(**model["physical"])
  # tools/migrate_layout.py
  def migrate_models(files: dict[str, str]) -> dict[str, str]     # old layout in, new layout out
  def migrate_lineage(lineage: dict, old_models: dict[str, dict]) -> dict   # FQN keys -> object ids
  ```
  Manifest shape: `{platform: str, subject_areas: {AreaName: [object id, ...]}}`.

- [ ] **Step 1: Write failing layout tests**: `platform_of("models/sqlserver/AW/Sales.Address.yaml") == "sqlserver"`; `platform_of("models/AW.yaml") is None`; `is_manifest("models/sqlserver/AW/model.yaml")` true and `is_manifest("models/sqlserver/AW/Address.yaml")` false; `load_models` skips the manifest; `file_stem` for a platform with `file_stem="{schema}.{name}"` returns `"Sales.Address"`.
- [ ] **Step 2: Write failing migration tests** with an in-memory old-layout input of three files (two schemas, `Sales/Address` and `Person/Address`, one with `subject_area: Sales`, one view): output has `models/sqlserver/AW/Sales.Address.yaml`, `models/sqlserver/AW/Person.Address.yaml`, `models/sqlserver/AW/model.yaml`; output tables have no `subject_area` and no `physical.platform`, `logical.description` is moved to a top-level `description` on the object and on every attribute, and `logical` keeps only `name`; manifest `subject_areas == {"Sales": [id,...], "Person": [id,...]}` with sorted ids; `migrate_lineage` rewrites `from`, `to` and consumer `reads` from `AW.Sales.Address` to the table's id and raises `ValueError` naming any FQN with no model.
- [ ] **Step 3: Run** both test files. Expected: FAIL.
- [ ] **Step 4: Implement** both modules. `migrate_models` takes the platform from each file's old `physical.platform`, the model name from `physical.database`, and groups old `subject_area` strings into the manifest. Key order in written tables: keep the input order minus removed fields.
- [ ] **Step 5: Add the CLI** `python -m tools.migrate_layout MODELS_ROOT [--lineage FILE]`: reads `MODELS_ROOT/models/**`, deletes the old files, writes the new ones; with `--lineage` rewrites that file in place (must run before deleting, since it needs the old models). Test with `tmp_path`.
- [ ] **Step 6: Run** both test files. Expected: PASS. **Commit** `feat: layout module and one-off migration`.

---

### Task 3: Cutover core: platform schemas, manifests, validation, fixtures

**Files:**
- Create: `platforms/sqlserver/{platform.yaml,schema.json,guidance.md}`, `schema/manifest.schema.json`
- Delete: `schema/model.schema.json` (moved)
- Modify: `tools/validate.py`, `tools/check_parse.py`, `tools/standards.py` (`main`), `tools/impact.py` (`main`), `tools/routing.py` (`main`), `tools/preview.py`, `tools/review.py` (`_models`, `precheck`), `tests/test_validate.py`, `tests/test_impact.py`, `tests/test_standards.py`, `tests/test_preview.py`, `tests/test_review.py`, `tests/test_paths.py`
- Migrate: `tests/fixtures/models/**` using `python -m tools.migrate_layout tests/fixtures`

**Interfaces:**
- Consumes: Task 1 `load_platforms`, Task 2 `layout.*`.
- Produces: `validate.model_errors(files: dict[str, str], platforms: dict[str, Platform] | None = None) -> list[str]` (same contract; `None` loads the real registry). Every consumer that parsed all files now calls `layout.load_models(files)`.
- `platforms/sqlserver/platform.yaml`: `name: SQL Server`, `aliases: [sql server, sqlserver, mssql, tsql]`, `namespace: schema`, `file_stem: "{schema}.{name}"`.
- `platforms/sqlserver/schema.json`: the old `model.schema.json` with `physical.platform` and `subject_area` removed; `description` (string, may be empty; D-01 judges it) required at object and attribute level; `logical` optional and reduced to `{name}`; `physical.required = [service, database, schema, name]`.

- [ ] **Step 1: Write failing validation tests** in `tests/test_validate.py` (use the existing inline `TABLE`/`table()` helpers; build files as `{"models/sqlserver/AW/Sales.Customer.yaml": yaml, "models/sqlserver/AW/model.yaml": manifest_yaml}`):
  - `test_valid_model_with_manifest_passes`.
  - `test_same_table_name_in_two_schemas_is_two_files`: files `Sales.Address.yaml` and `Person.Address.yaml` with distinct ids pass.
  - `test_file_name_must_match_the_platform_stem`: `Customer.yaml` for a `Sales.Customer` table gives an error naming the expected `Sales.Customer.yaml`.
  - `test_unknown_platform_folder_is_an_error`: `models/oracle/AW/x.yaml` → message contains `oracle`.
  - `test_manifest_platform_must_match_its_folder`.
  - `test_model_without_manifest_is_an_error`.
  - `test_subject_area_lists_unknown_id`, `test_subject_area_lists_an_id_twice`: errors name the area and id.
  - `test_table_in_no_area_and_in_two_areas_are_valid`.
  - `test_physical_only_table_is_valid` (no `logical` anywhere, `description` present).
  - `test_description_lives_on_the_object_and_attribute`: `logical.description` is rejected; a missing top-level `description` is an error.
  - `test_old_subject_area_field_on_a_table_is_rejected` (additionalProperties).
  - `test_reference_into_another_model_is_an_error`: a relationship whose `to` exists only in a second model gives `refers to <id>, which is in another model`.
  - `test_unparseable_manifest_does_not_raise`.
- [ ] **Step 2: Run** `tests/test_validate.py`. Expected: FAIL.
- [ ] **Step 3: Create** the `platforms/sqlserver/*` files and `schema/manifest.schema.json` (`platform` required string, `subject_areas` optional object of string→array of id strings, `additionalProperties: false`). `guidance.md` holds what the assistant and reviewer need to know about SQL Server (type names, schemas, `dbo`, bit flags), written from the current `authoring/` text.
- [ ] **Step 4: Implement** `validate.model_errors`: group files by model dir; for each table pick `platforms[platform_of(path)]`'s schema validator (cache by platform id); check the stem against `file_stem`; validate manifests with `manifest.schema.json`; check manifest platform equals folder, every listed id exists in that model, no duplicate id within an area; ids unique across the repository; `to` and `depends_on` targets must be in the same model (distinct message when the id exists elsewhere). Keep the `only .yaml files belong under models/` error.
- [ ] **Step 5: Wire the loaders**: replace every "yaml.safe_load every file" with `layout.load_models` in `standards.main`, `impact.main`, `routing.main`, `preview.preview`, `review._models`. `check_parse.parse_errors` stays file-generic. `review.precheck` now returns `"invalid"` for an unknown platform through `model_errors`. Fixture-reading tests (`test_impact`, `test_standards`, `test_preview`, `test_review`, `test_paths`) switch to `layout.load_models` and the new fixture paths (`models/sqlserver/AdventureWorks2019/Sales.CreditCard.yaml`).
- [ ] **Step 6: Migrate the fixtures** `.venv/Scripts/python -m tools.migrate_layout tests/fixtures`, then confirm `git status` shows renames, two `model.yaml`, no `Sales/` style folders.
- [ ] **Step 7: Add the manifest-only change tests** (Review Focus 3) to `tests/test_routing.py`, `tests/test_standards.py`, `tests/test_impact.py`: editing only a `subject_areas` entry yields labels `change:other`, no findings, an impact report "No model changes."
- [ ] **Step 8: Run** `.venv/Scripts/python -m pytest -q`. Expected: all PASS (identity is still `Database.Schema.Name` built from `physical` fields; Task 4 changes that).
- [ ] **Step 9: Commit** `feat: platform schemas, model manifests and validation; migrate fixtures`.

---

### Task 4: Object ids become the identity (lineage, diff, impact, ERD)

**Files:**
- Modify: `tools/diff_classify.py`, `tools/impact.py`, `tools/erd.py`, `tools/lineage/__init__.py` (docstrings only), `tools/review.py` (`prompt_for` change lines), `tools/extract/build.py` (`build_lineage`), `lineage/lineage.json`, `tools/extract/synthetic_lineage.json`, `tests/test_impact.py`, `tests/test_standards.py`, `tests/test_extract.py`

**Interfaces:**
- Consumes: Task 2 `migrate_lineage`.
- Produces: `Change.fqn` is removed. `Change` keeps `object_id`; lineage nodes, `Hit.name`, `Impact` subjects and `LineageProvider` arguments are object ids. `erd._entity(model)` is `_name(model["id"])`. Report headings show `<object id>` and `<object id>.<column>`.

- [ ] **Step 1: Update failing tests**: in `tests/test_impact.py` and `tests/test_standards.py` replace FQN literals (`AW.Sales.Customer`) with ids in lineage fixtures and expected strings; add `test_two_schemas_with_the_same_table_name_have_separate_lineage` (edges for `aw.sales.address` and `aw.person.address` stay apart). Add `test_lineage_json_names_only_existing_ids`: every edge end and consumer `reads` in `lineage/lineage.json` is an id of a fixture model.
- [ ] **Step 2: Run** those tests. Expected: FAIL.
- [ ] **Step 3: Migrate lineage once**: run `migrate_lineage` over `lineage/lineage.json` and `tools/extract/synthetic_lineage.json` using the pre-cutover model set, by checking out the old fixtures from `git show HEAD~1:` (Task 3's parent) or using the models' `physical.database/schema/name` (they are still in the migrated tables; build the FQN→id map from them). Commit the two JSON files.
- [ ] **Step 4: Implement** the identity change in `diff_classify`, `impact._walk`/`assess` (objects index by `m["id"]`), `erd`, and `extract.build.build_lineage` (edges between ids via `_object_id`; synthetic file already ids). `_fqn` is deleted.
- [ ] **Step 5: Run** `.venv/Scripts/python -m pytest -q`. Expected: PASS.
- [ ] **Step 6: Commit** `refactor: object ids are the identity used by lineage, diff and impact`.

---

### Task 5: Rule applicability per platform, physical-only safe checks

**Files:**
- Modify: `standards/rules.yaml`, `tools/standards.py` (`findings`), `tools/checks.py`, `tools/rules_md.py`, `standards/RULES.md` (regenerated), `tests/test_standards.py`, `tests/test_skills.py`

**Interfaces:**
- Consumes: `layout.platform_of`, `platforms.load_platforms`.
- Produces:
  ```python
  # tools/standards.py
  def applicable(rules: list[dict], platform: str) -> list[dict]
  ```
  Returns the rules whose `platforms` (default: all) contains `platform`, each as a copy whose `params` is `rule.get("params", {})` overlaid key by key with `rule.get("platform_params", {}).get(platform, {})`. `findings(models, rules)` calls it per model path using `platform_of(path)`.
  Rule file keys: `platforms: [ids]` and `platform_params: {id: {key: value}}`.

- [ ] **Step 1: Write failing tests** in `tests/test_standards.py`:
  - `test_a_rule_without_platforms_applies_everywhere`.
  - `test_platforms_restrict_a_rule`: T-01 style rule listed for `sqlserver` returns no finding for a model whose path is under `models/docdb/...` (use a fixture rule list).
  - `test_platform_params_override_params_key_by_key`: only the overridden key changes.
  - `test_every_platform_named_in_rules_exists_in_the_registry`: against the real registry.
  - `test_physical_only_table_runs_every_check_without_error` (Review Focus 4): table and attributes without `logical`; D-01 still reports an empty `description`; all other deterministic checks run.
  - `test_rules_md_lists_platforms`: generated table has a Platforms column showing `all` or the ids.
- [ ] **Step 2: Run** `tests/test_standards.py`. Expected: FAIL.
- [ ] **Step 3: Implement** `applicable`; change `findings` to filter per path; update `D-01` in `tools/checks.py` to read the top-level `description` of the object and of each attribute (no skipping for physical-only models) and leave all other checks unchanged; extend `rules_md.render` with the column.
- [ ] **Step 4: Edit `standards/rules.yaml`**: add `platforms: [sqlserver]` to T-01 and T-02 (SQL Server types); leave the rest on the default. State in the pull request that K-01/K-02 and the N rules are intentionally still "all platforms" until each platform's data architects decide. Regenerate `RULES.md` with `.venv/Scripts/python -m tools.rules_md`.
- [ ] **Step 5: Run** the full suite. Expected: PASS. **Commit** `feat: rules declare the platforms they apply to`.

---

### Task 6: Platform-aware AI review and assistant tooling

**Files:**
- Modify: `tools/review.py` (`build_prompt`, `prompt_for`), `authoring/skills/model-review/SKILL.md`, `tests/test_review.py`
- Modify: `tools/platforms.py` (nothing new if Task 1 CLI is complete)

**Interfaces:**
- Produces: `build_prompt(rules, exceptions, changed, changes, impact, validator, body, platform_guidance: str = "")` adds a `PLATFORM GUIDANCE` section (one block per platform touched: its id and `guidance.md`). `prompt_for` computes the touched platforms from the changed paths, passes the rule catalog filtered to those platforms (YAML of `applicable(...)` union, each rule keeping its `platforms` key), and the guidance.

- [ ] **Step 1: Write failing tests**: `test_prompt_contains_guidance_for_each_touched_platform_only`; `test_catalog_in_the_prompt_omits_rules_for_other_platforms` (a rule restricted to another platform is absent); `test_a_manifest_only_change_still_names_the_platform`; `test_precheck_is_invalid_for_an_unknown_platform` (no traceback).
- [ ] **Step 2: Run** `tests/test_review.py`. Expected: FAIL.
- [ ] **Step 3: Implement** the three changes in `tools/review.py`. Do not alter `normalize` or the output schema.
- [ ] **Step 4: Update `model-review/SKILL.md`**: Inputs gain "the guidance for each platform the change touches"; Procedure: judge only rules in the catalog given (already filtered), read the platform guidance before judging, and if a changed model's platform cannot be determined say so in an observation instead of guessing.
- [ ] **Step 5: Run** the full suite. Expected: PASS. **Commit** `feat: AI review reads platform guidance and the platform's rules`.

---

### Task 7: Extractor writes the new layout

**Files:**
- Modify: `tools/extract/build.py`, `tools/extract/__main__.py`, `tests/test_extract.py`

**Interfaces:**
- Produces: `build_models(catalog, logical_names) -> dict[str, dict]` keyed `models/sqlserver/{database}/{schema}.{name}.yaml`, without `subject_area` and `physical.platform`, with top-level `description` on object and attributes and `logical: {name}` only; new `build_manifests(catalog, models) -> dict[str, dict]` keyed `models/sqlserver/{database}/model.yaml` with `subject_areas` grouped as before (schema name; `Warehouse` for `*DW2019`); `__main__` writes both.

- [ ] **Step 1: Update failing tests** in `tests/test_extract.py`: new paths, no `subject_area`, `build_manifests` content (areas and sorted ids), two schemas with the same table name produce two files.
- [ ] **Step 2: Run** `tests/test_extract.py`. Expected: FAIL.
- [ ] **Step 3: Implement** the changes; `__main__` validates `model_errors(files)` over tables and manifests together before writing, and removes only `models/sqlserver/{database}` folders it regenerates.
- [ ] **Step 4: Run** the full suite. Expected: PASS. **Commit** `feat: extractor writes platform layout and manifests`.

---

### Task 8: Authoring guidance: platform asking, subject areas, no schema folders

**Files:**
- Modify: `authoring/CLAUDE.md`, `authoring/skills/model-change/SKILL.md`, `authoring/skills/impact-preview/SKILL.md`, `authoring/skills/open-model-pr/SKILL.md`, `tests/test_skills.py`

**Interfaces:**
- Consumes: `python -m tools.platforms resolve|guidance|list`.

- [ ] **Step 1: Write failing tests** in `tests/test_skills.py`: `test_model_change_asks_for_the_platform` (the skill text mentions `python -m tools.platforms resolve` and says to ask when it returns zero or several matches); `test_guidance_describes_the_new_layout` (contains `models/<platform>/<Model>/` and no `<Database>/<Schema>` string anywhere in `authoring/`); `test_guidance_mentions_subject_areas_in_model_yaml`. Existing tests (no rule ids, tool modules exist) must keep passing.
- [ ] **Step 2: Run** `tests/test_skills.py`. Expected: FAIL.
- [ ] **Step 3: Rewrite** the guidance:
  - `CLAUDE.md` layout table: `models/<platform>/<Model>/model.yaml` and `<stem>.yaml`; `.app/platforms/` replaces `.app/schema/model.schema.json`.
  - `model-change`: first step is the platform. Existing model: read it from `model.yaml`. New request: run `python -m tools.platforms resolve "<what the person said>"`; one match, state it and continue; none or several, ask which platform in plain words (Databricks means lakehouse or lakebase); then read `python -m tools.platforms guidance <id>`. Add: subject areas are edited in `model.yaml` and every table id listed must exist; physical-only models are allowed where the platform schema allows.
  - `impact-preview`/`open-model-pr`: path wording only.
- [ ] **Step 4: Run** the full suite. Expected: PASS. **Commit** `docs: assistant guidance for platforms, subject areas and the new layout`.

---

### Task 9: Docs, pin review, cutover release procedure

**Files:**
- Modify: `CLAUDE.md`, `docs/releasing.md`, `tools/pin_review.py`, `tests/test_pin_review.py`
- Create: `docs/adding-a-platform.md`

- [ ] **Step 1: Write failing test** in `tests/test_pin_review.py`: a pin move that changes `platforms/sqlserver/schema.json` is listed in the flagged group with the meaning "the platforms and what a model file may contain on each".
- [ ] **Step 2: Run** `tests/test_pin_review.py`. Expected: FAIL.
- [ ] **Step 3: Implement** by adding `("platforms/", ...)` to `_FLAGGED` before `("tools/", ...)`.
- [ ] **Step 4: Write docs.** `CLAUDE.md` "What is where": add `platforms/`, change the `schema/` row to the manifest schema, `models/` layout sentence. `docs/adding-a-platform.md`: the files to create, `file_stem`, how `namespace` is used, aliases, rule `platforms`/`platform_params`, and how to test with `tests/fixtures/platforms`. `docs/releasing.md`: add a "Cutover release" section: (1) merge this work, tag, note the sha; (2) in the models repository on a branch, run `python -m tools.migrate_layout . ` with the new app checkout, review the diff (renames only, `model.yaml` added), (3) the same branch moves `app.pin` to the new sha; the pull request needs data architect approval; (4) nobody works in the models repository between the app tag and that merge.
- [ ] **Step 5: Run** the full suite and `.venv/Scripts/python -m tools.rules_md && rtk git diff --stat standards/RULES.md` (no change expected). Expected: PASS, clean diff.
- [ ] **Step 6: Commit** `docs: platforms, release cutover and pin review`.

---

## Self-review notes

- **Spec coverage:** R1 platforms (T1, T3, T5, T6, T8); separate schema per platform (T3); rules `platforms` (T5); subject areas (T2, T3, T7); no schema folders (T2, T3, T7); AI awareness for assistant and reviewer (T1, T6, T8); physical-only (T3, T5); ids global, no cross-model references (T3, T4); migration and cutover (T2, T3, T9); mapping rules out of scope (kept separable blocks, T3 schema).
- **Calls made without you (check these):** drop `physical.platform` (the manifest and folder carry it); `display = object id` in reports; subject areas reference object ids; T-01 and T-02 restricted to `sqlserver`; only `sqlserver` ships as a real platform, others are added by data architects with `docs/adding-a-platform.md` (the Databricks ambiguity is proven with test fixtures, not production data); SQL Server file stem `{schema}.{name}`.
- **Resolved:** one `description` per object and attribute serves both views; physical-only models carry it like any other. Also resolved: OpenMetadata data is fetched, never stored.
