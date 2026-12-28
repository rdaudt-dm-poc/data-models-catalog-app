# ERD PR Viewer Implementation Plan

**Status (checked 2026-12-27):** Built (v0.6.0). `erd-preview.yml` is in the models repository. Checkboxes below were not ticked during the work.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every PR that changes model files gets a link, in its own comment, to an interactive read-only ERD with the change drawn on it, published on GitHub Pages under `pr/<n>/`.

**Architecture:** `tools/erd_data.py` turns `{path: text}` model files (base and head) into one JSON-able diagram dict. `tools/erd_html.py` embeds that dict, plus an inline JS/CSS renderer from `tools/erd_assets/`, in one self-contained HTML file. A new `erd-preview.yml` workflow in the models repository builds it with the pinned app and publishes it to `gh-pages`.

**Tech Stack:** Python 3.12, PyYAML, pytest (all existing); vanilla JavaScript + SVG, no libraries; `node` only for optional JS unit tests; GitHub Actions + Pages.

**Spec:** `docs/superpowers/specs/2026-12-12-erd-pr-viewer-design.md`

## Global Constraints

- The page is a single static file with no remote scripts; it works offline.
- Scope limits, as constants in one module: `WARN_AT = 150` (above it, refuse unless `allow_large`), `HARD_CAP = 1500` (above it, always refuse), `DETAIL_BELOW = 100` (loaded tables above this draw name-only boxes). Counts are loaded tables, stubs excluded. Depth is 0 to 3, default 1.
- Every name, description and type from the PR is escaped for HTML and for the embedded JSON. The PR is untrusted data.
- No new Python dependencies. Python 3.12. Plain functions over `{path: text}` mappings, like `tools/impact.py`.
- `diff_classify`, `tools/impact.py`, `tools/review.py` and the impact comment are not changed.
- The preview is advisory: it never blocks a PR and adds no required check. PRs from forks get no preview.
- The preview has its own comment, marker `<!-- erd-preview -->`.
- URL: `https://rdaudt-dm-poc.github.io/data-models-catalog/pr/<n>/`. Pages is not enabled yet; enabling it (source branch `gh-pages`) is a one-time admin step.
- `contents: write` goes only in the publish job, which runs no PR-supplied code. Actions are pinned to full commit SHAs. Workflow checkouts never take a ref from the event.
- The workflow lives in the models repository (`rdaudt-dm-poc/data-models-catalog`, local clone `D:\projects\dmc-da`) and needs a PR there approved by a DA. It reaches production only after a release here and an `app.pin` move (`docs/releasing.md`).
- Run tests with `.venv/Scripts/python -m pytest -q`. Commit messages end with the two attribution lines from the session reminder.

## Review Focus

1. **Hostile names** (`</script>`, `<img onerror>`, quotes, U+2028 in table, column, relationship and model names): the page must not execute them. Task 6.
2. **A PR that only deletes** a table or a whole model: every object is a ghost, nothing crashes, the page still opens. Task 2.
3. **A very large model and an over-broad scope** (a 5,000-table model with `--model` alone, or a pattern like `*`): asks above 150, refuses above 1,500, embeds columns only for loaded tables, and a pattern that matches nothing is an error, not an empty page. Tasks 3, 4 and 7.
4. **A relationship to a missing target, a self-reference, a cycle between two tables:** drawn (stub, loop, two edges) and laid out without error. Tasks 3 and 7.
5. **A PR that fails validation or has unparseable YAML:** no page is built from partial data; the comment says why. Task 8.

---

## Data shape (used by Tasks 1 to 8)

```
Diagram = {"version": 1, "title": str, "notes": [str], "models": [Model]}
Model   = {"key": "models/sqlserver/AdventureWorks2019", "areas": {area: [object_id]},
           "nodes": [Node], "edges": [Edge], "changed": [object_id], "default": [object_id],
           "index": [{"id", "name", "area"}],   # every object of the model, no columns
           "scope": {"description": str, "loaded": int, "total": int}}
Node    = {"id", "name", "schema", "kind": "table"|"view"|"stub",
           "status": "unchanged"|"added"|"removed"|"changed"|"renamed",
           "columns": [Column], "marks": [Mark], "impact": [{"name","kind","uses"}]}
Column  = {"id", "name", "type", "nullable": bool, "pk": bool,
           "status": same set, "detail": str, "marks": [kind]}
Edge    = {"id", "from", "to", "columns": [[src_col, dst_col]], "cardinality": str,
           "kind": "relationship"|"depends_on", "status": "unchanged"|"added"|"removed"|"changed"}
Mark    = {"kind": str, "element": str, "detail": str, "breaking": bool}
```

`Node.name` is `schema.name` from `physical`. `Edge.id` is the relationship `id`, or `<from>--depends_on--<to>`.

### Task 1: Graph with ghosts

**Files:**
- Create: `tools/erd_data.py`
- Test: `tests/test_erd_data.py`

**Interfaces:**
- Consumes: `tools.layout.load_models(files) -> {path: model}`, `load_manifests(files) -> {model_dir: manifest}`, `model_dir(path)`; model YAML shape (`attributes[].physical.{name,type,nullable}`, `keys.primary` as column names, `relationships[{id,to,columns:{src: dst},cardinality}]`, `depends_on` ids on views).
- Produces: `build_diagram(base_texts: dict[str, str], head_texts: dict[str, str], *, lineage=None, title: str = "") -> dict` returning a `Diagram` with one `Model` per model directory present in base or head, `nodes`/`edges` merged from both sides (removed items kept as `status: "removed"`, new ones `"added"`), `areas` from `model.yaml`. `changed` and `default` are left empty here.

- [ ] **Step 1: Write failing tests** in `tests/test_erd_data.py`, building small models with helpers like those in `tests/test_impact.py`:
  - `test_one_model_per_directory`: head with two models gives two `Model`s keyed `models/sqlserver/AW` and `models/sqlserver/DW`.
  - `test_nodes_carry_columns_and_primary_key`: a table with `keys.primary: ["OrderID"]` has `pk: True` on that column only.
  - `test_relationship_becomes_edge`: relationship `to` another table gives an edge with `columns == [["CustomerID", "CustomerID"]]`, `cardinality == "many-to-one"`, `kind == "relationship"`.
  - `test_view_depends_on_becomes_edge`: a view with `depends_on: [table_id]` gives a `depends_on` edge from the view to the table.
  - `test_removed_table_is_kept_as_ghost`: table only in base has `status == "removed"`; table only in head has `"added"`.
  - `test_removed_column_and_relationship_are_ghosts`.
  - `test_areas_come_from_manifest`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest -q tests/test_erd_data.py`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement `build_diagram`** in `tools/erd_data.py`. Index objects by `id` from both sides, head wins for content, base fills what head lacks. Statuses for "changed" come in Task 2; here set `unchanged`/`added`/`removed` only.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: ERD diagram data from model files`.

### Task 2: Change marks

**Files:**
- Modify: `tools/erd_data.py`
- Test: `tests/test_erd_data.py`

**Interfaces:**
- Consumes: Task 1's `build_diagram`; `tools.diff_classify.classify(base, head) -> list[Change]` and `BREAKING` (kinds, `element`, `object_id`, `column`, `detail`).
- Produces: `build_diagram` now fills `Node.marks`, `Column.marks`/`detail`/`status`, `Node.status` of `"changed"`/`"renamed"`, `Model.changed` (ids of objects with any mark or status other than unchanged), and relationship status `"changed"` when `to`, `columns` or `cardinality` differ. Relationship and `depends_on` differences are computed in this module, not in `diff_classify`.

- [ ] **Step 1: Write failing tests:**
  - `test_type_change_marks_column_and_object`: `int` to `bigint` gives `Column.marks == ["type_widened"]`, `detail == "int to bigint"`, node `status == "changed"`, object id in `changed`; a narrowing mark has `breaking: True`.
  - `test_renamed_column_is_drawn_once_at_new_name`: one column, new name, `status == "renamed"`, `detail == "was OldName"`.
  - `test_renamed_object_status`.
  - `test_relationship_change_is_marked`: changed `columns` gives edge `status == "changed"`.
  - `test_pr_that_only_deletes_a_whole_model`: head empty, base one model: model still present, all nodes `removed`, `changed` lists them, no exception.
  - `test_unchanged_model_has_empty_changed`.
- [ ] **Step 2: Run** the file. Expected: new tests FAIL.
- [ ] **Step 3: Implement.** Call `classify` on `load_models` of both sides; map changes by `element`. A renamed column keeps its stable id, so match by id (the same rule as `classify`).
- [ ] **Step 4: Run** the file. Expected: PASS.
- [ ] **Step 5: Commit** `feat: change marks on the ERD data`.

### Task 3: Neighbours and stubs

**Files:**
- Modify: `tools/erd_data.py`
- Test: `tests/test_erd_data.py`

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces: `expand(seed: set[str], edges: list[dict], depth: int) -> set[str]` in `tools/erd_data.py`: the seed plus `depth` hops of neighbours in both directions (relationship either way, and `depends_on` either way, so views count). `Model.default` is `expand(changed, edges, 1)`; with nothing changed it is empty (Task 4 supplies the scope in browse mode). References are resolved across all models in the inputs: an edge to an object in another model keeps the edge and adds a `kind: "stub"` node (`columns: []`, name from the id) to the referencing model. A `to` that exists nowhere also becomes a stub. A self-reference is a normal edge with `from == to`.

- [ ] **Step 1: Write failing tests:**
  - `test_default_is_changed_plus_one_hop`: chain A-B-C-D, change B: `default == {A, B, C}`.
  - `test_view_is_a_neighbour_through_depends_on`.
  - `test_large_model_default_stays_small`: 300 tables, 1 change on a table with 2 neighbours: `len(default) <= 3`, `len(nodes) == 300`.
  - `test_cross_model_reference_adds_stub_in_referencing_model`.
  - `test_missing_target_becomes_stub_not_error`.
  - `test_self_reference_and_two_table_cycle_are_kept`.
  - `test_expand_depth_zero_returns_the_seed_and_depth_two_reaches_two_hops`.
  - `test_no_changes_means_empty_default`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** neighbour expansion over the edge list; stubs are created after edges are built.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: default scope and stubs for the ERD data`.

### Task 4: Scope selection and size limits

**Files:**
- Create: `tools/erd_scope.py`
- Modify: `tools/erd_data.py`
- Test: `tests/test_erd_scope.py`

**Interfaces:**
- Consumes: Task 3's `expand`; manifests' `subject_areas` via `tools.layout.load_manifests`.
- Produces in `tools/erd_scope.py`:
  - constants `WARN_AT = 150`, `HARD_CAP = 1500`, `DETAIL_BELOW = 100`, `MAX_DEPTH = 3`.
  - `@dataclass(frozen=True) class Scope` with `model: str | None = None`, `tables: tuple[str, ...] = ()`, `areas: tuple[str, ...] = ()`, `whole_model: bool = False`, `changed: bool = False`, `depth: int = 1`, `allow_large: bool = False`.
  - exceptions `ScopeError(Exception)`, `ScopeNeedsConfirmation(ScopeError)` (above `WARN_AT`, not `allow_large`), `ScopeTooLarge(ScopeError)` (above `HARD_CAP`, always), `ScopeEmpty(ScopeError)` (a pattern or area matched nothing). Messages name the count and the next step (`--allow-large`, or an area or table pattern).
  - `select(model: dict, scope: Scope) -> set[str]`: the loaded object ids of one `Model` dict (before pruning), case-insensitive `fnmatch` on `schema.name`, areas by exact name, plus `expand(..., scope.depth)`. Depth above `MAX_DEPTH` is a `ScopeError`.
- Modifies `build_diagram(..., scope: Scope | None = None)`: with `scope=None` it uses `Scope(changed=True, depth=1)` and does not raise for size at or below `HARD_CAP` (the PR's own change is the scope; the 150 limit does not ask). With an explicit scope, limits apply as above. Each `Model` is pruned to the loaded nodes and edges among them; objects the loaded nodes point to beyond the depth become stubs; `Model.index` lists every object (`id`, `name`, `area`); `Model.scope` carries `description` (for the banner, e.g. `changed + 1 hop`), `loaded` and `total`. A model with nothing selected is dropped from the diagram.

- [ ] **Step 1: Write failing tests** in `tests/test_erd_scope.py`:
  - `test_table_glob_is_case_insensitive_on_schema_dot_name`: `sales.salesorder*` loads `Sales.SalesOrderHeader` and `Sales.SalesOrderDetail`.
  - `test_area_selects_its_objects`.
  - `test_union_of_table_and_area`.
  - `test_depth_adds_neighbours_and_stubs_mark_the_rest`: depth 1 on a chain of 5 loads 3 tables plus one stub on each side that has a further neighbour.
  - `test_pattern_matching_nothing_raises_scope_empty`; same for an unknown area.
  - `test_depth_above_three_is_rejected`.
  - `test_whole_model_of_151_tables_needs_confirmation_and_allow_large_passes`.
  - `test_whole_model_of_1501_tables_is_refused_even_with_allow_large`.
  - `test_limits_count_loaded_tables_not_stubs`.
  - `test_pr_scope_over_150_loads_but_over_1500_is_refused`.
  - `test_columns_are_embedded_only_for_loaded_tables`: a table outside the scope appears only in `index` and has no columns anywhere in the diagram dict.
  - `test_index_lists_every_object_of_the_model`.
  - `test_scope_description_and_counts`: `scope == {"description": "changed + 1 hop", "loaded": 3, "total": 5}`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest -q tests/test_erd_scope.py`. Expected: FAIL.
- [ ] **Step 3: Implement** `erd_scope.py` and the `build_diagram` change. Build the full per-model graph first (Tasks 1 to 3), then prune; pruning keeps only edges whose ends are both loaded or one a stub.
- [ ] **Step 4: Run** `tests/test_erd_scope.py` and `tests/test_erd_data.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: ERD scope selection and size limits`.

### Task 5: Impact on nodes

**Files:**
- Modify: `tools/erd_data.py`
- Test: `tests/test_erd_data.py`

**Interfaces:**
- Consumes: `tools.impact.assess(changes, base_models, lineage) -> list[Impact]` (`Impact.change`, `.rating`, `.hits[Hit(name, kind, uses)]`); `tools.lineage.FileLineage`.
- Produces: `Node.impact` filled for changed objects with the hits where `uses` is true, deduplicated by `name`. With `lineage=None`, `impact` stays empty and `Diagram.notes` gets `"Impact omitted: lineage is not available."`. `Mark.breaking` is true when the impact rating is `breaking`, or the kind is in `BREAKING`.

- [ ] **Step 1: Write failing tests** with a fake lineage object (same shape as in `tests/test_impact.py`): `test_impact_hits_attach_to_the_changed_node`, `test_missing_lineage_adds_a_note_and_no_impact`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** by calling `assess` once for all changes and grouping hits by `change.object_id`.
- [ ] **Step 4: Run** the whole file. Expected: PASS.
- [ ] **Step 5: Commit** `feat: impact hits on the ERD data`.

### Task 6: Safe HTML page

**Files:**
- Create: `tools/erd_html.py`, `tools/erd_assets/page.html`, `tools/erd_assets/erd.css`, `tools/erd_assets/erd.js` (placeholder renderer that prints node names, replaced in Task 7)
- Test: `tests/test_erd_html.py`

**Interfaces:**
- Consumes: `build_diagram`.
- Produces: `render_page(diagram: dict) -> str`, a complete HTML document with CSS, JS and the diagram JSON inline, no `src=` or `href=` to anything remote. The JSON is placed in `<script type="application/json" id="erd-data">` with `<`, `>`, `&`, U+2028 and U+2029 written as `\uXXXX`. The page title is escaped. The renderer reads the data with `JSON.parse(textContent)` and writes text only through `textContent` / `setAttribute`, never `innerHTML`.

- [ ] **Step 1: Write failing tests:**
  - `test_page_has_no_remote_references`: no `http://`, `https://` or `//cdn` in the output for a fixture diagram.
  - `test_hostile_names_cannot_close_the_data_script`: names containing `</script><script>alert(1)</script>`, `"><img src=x onerror=alert(1)>`, `\u2028`, and a quote: the output contains exactly one `</script>` per script block, none of the raw payloads, and `json.loads` of the extracted data block equals the original diagram.
  - `test_title_is_escaped`.
  - `test_renderer_never_uses_inner_html`: `"innerHTML"` not in `erd.js`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement `render_page`.** Read the assets next to the module with `Path(__file__)`. Use `json.dumps(..., ensure_ascii=True)` plus the replacements above.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: self-contained ERD page with escaped data`.

### Task 7: Renderer

**Files:**
- Create: `tools/erd_assets/layout.js` (pure functions), `tests/test_erd_layout_js.py`
- Modify: `tools/erd_assets/erd.js`, `erd.css`, `page.html`, `tools/erd_html.py` (inline `layout.js` too)

**Interfaces:**
- Consumes: the `Diagram` JSON from Task 6.
- Produces, in `layout.js` (global `ErdLayout`): `layered(nodes, edges, direction) -> {id: {x, y, w, h}}` with `direction` `"LR"` or `"TB"`; `grid(nodes) -> same`; `byArea(nodes, areas) -> same`. All three must return a position for every node, including isolated nodes, self-references and cycles, and must not loop forever on a cycle.
- `erd.js` draws SVG: a box per node (title, columns with type, PK marker), crow's-foot lines per edge, marks as colour **and** a text prefix (`+`, `~`, `−`, `⚠`) so colour is never the only signal; ghosts dashed with strike-through. UI: pan, wheel zoom, drag a table, fit, layout picker (left-to-right, top-down, grid, by subject area), scope switch within what was loaded (changed only / with neighbours / all loaded, default "with neighbours", or "all loaded" when `changed` is empty), a banner from `Model.scope` (e.g. "changed + 1 hop · 12 of 4,812 tables loaded"), name-only boxes when more than `DETAIL_BELOW` (100) tables are loaded with columns shown at zoom 0.8 or above or when a table is selected, a search that also lists index entries that are not loaded as "not loaded: widen the scope", search box, model switcher when there is more than one model, legend, a notes line, and a side list on click showing the node's marks and impact hits.

- [ ] **Step 1: Write failing JS-layout tests** in `tests/test_erd_layout_js.py`, run through `subprocess` with `node`, skipped with `pytest.mark.skipif(shutil.which("node") is None, ...)`: every node gets a position; positions do not overlap; a two-node cycle and a self-reference terminate; 500 nodes finish in under 2 seconds.
- [ ] **Step 2: Run.** Expected: FAIL (or SKIPPED without node, which the plan reports, not hides).
- [ ] **Step 3: Implement `layout.js`**, layered layout by longest-path ranking with cycle edges ignored for ranking.
- [ ] **Step 4: Implement `erd.js`/CSS/page** to the behavior above. Keep text output on `textContent`.
- [ ] **Step 5: Run** `tests/test_erd_html.py` again (the no-`innerHTML` and no-remote tests now cover the real renderer) and the layout tests. Expected: PASS.
- [ ] **Step 6: Check in a browser.** Generate the page for the fixture models (`python -m tools.erd_html --model tests/fixtures/models/sqlserver/AdventureWorks2019 --out <dir>`, Task 8), open `<dir>/index.html` and confirm each behavior listed above, including a hostile-name fixture. Record what was checked in the commit body.
- [ ] **Step 7: Commit** `feat: interactive ERD renderer`.

### Task 8: Command line and comment text

**Files:**
- Modify: `tools/erd_html.py`
- Test: `tests/test_erd_html.py`

**Interfaces:**
- Consumes: `tools.check_parse.load_change(base, head)`, `parse_errors`, `model_files`; `tools.validate.model_errors(files)`; `tools.impact.LINEAGE`, `FileLineage.from_file`.
- Produces:
  - `python -m tools.erd_html BASE HEAD --out DIR [--comment-out FILE] [--url URL]` (PR mode, `Scope(changed=True, depth=1)`; `--depth` may widen it): reads both sides from git objects, builds `DIR/index.html` and no other files. If either side fails `parse_errors` or the head fails `model_errors`, writes no page, exits 0, and the comment says so with the reasons. A `ScopeTooLarge` (the PR changes, with neighbours, more than 1,500 tables) writes no page and the comment says so and points to browse mode. If no model file changed, writes no page and the comment says "No model files changed."
  - `python -m tools.erd_html --model models/<platform>/<model> [--table PATTERN]... [--area NAME]... [--depth N] [--allow-large] --out DIR` (browse mode): the working tree, base empty, no marks. `--model` alone is the whole model (`whole_model=True`); with `--table` or `--area` it only says where names resolve. A `ScopeNeedsConfirmation`, `ScopeTooLarge` or `ScopeEmpty` prints its message to stderr and exits 2 with no page.
  - `preview_comment(url: str | None, problem: str | None) -> str`: starts with `<!-- erd-preview -->`; with `url` a line `ERD preview: <url>`; with `problem` the sentence "No ERD preview: <problem>"; names from the PR are shown as code with backticks, pipes, angle brackets and newlines stripped (the rule `tools.impact._safe` applies).

- [ ] **Step 1: Write failing tests:** `test_preview_comment_variants`, `test_comment_strips_markup_from_problem`, `test_pr_with_no_model_change_builds_no_page` (using a temporary git repo), `test_failing_validation_builds_no_page_and_says_why`, `test_unparseable_yaml_builds_no_page`, `test_browse_whole_model_over_150_exits_2_without_allow_large`, `test_browse_table_pattern_with_no_match_exits_2`, `test_browse_scope_flags_reach_the_diagram`, `test_pr_over_the_cap_builds_no_page_and_says_so`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** `main()` with `argparse`; reuse `impact.main`'s structure. Any exception in the build is caught at the top, written into the comment as the problem, and exit code stays 0.
- [ ] **Step 4: Run** the whole suite: `.venv/Scripts/python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: ERD viewer command line and PR comment`.

### Task 9: Docs and release note

**Files:**
- Create: `docs/erd-viewer.md`
- Modify: `docs/releasing.md` (one paragraph: a pin move now also activates the preview workflow's tool changes), the spec status line to `approved`

- [ ] **Step 1: Write `docs/erd-viewer.md`:** how to run browse and PR mode locally, the scope flags, depth and the 150 / 1,500 / 100 limits with how to pick a scope for a large model, what the page shows, the Pages one-time setup (enable Pages with source branch `gh-pages`), how previews are cleaned up, and the security rules (PR is data, escaped, no remote scripts).
- [ ] **Step 2: Add the release note** to `docs/releasing.md`.
- [ ] **Step 3: Commit** `docs: ERD viewer`.
- [ ] **Step 4: Open the PR here** from branch `feat/erd-pr-viewer`; the `tool-tests` check must pass. The PR text says the change adds a tool and no enforced rule, so no DA approval is needed here.

### Task 10: Preview workflow in the models repository

**Files (in `D:\projects\dmc-da`, a separate PR to `rdaudt-dm-poc/data-models-catalog`, after Task 9 is merged and released):**
- Create: `.github/workflows/erd-preview.yml`
- Modify: `tests/test_workflows.py`

**Interfaces:**
- Consumes: the app's `python -m tools.erd_html` command; the `review.yml` pin-and-install steps (copy them exactly: pin step, `.app` checkout, install and `tools.__file__` check).
- Produces: workflow `erd-preview`, trigger `pull_request_target` only, `branches: [main]`, types `opened, synchronize, reopened, closed`, `concurrency` group `erd-preview-<pr number>` with `cancel-in-progress: true`. Jobs:
  - `build` (`contents: read`, skipped on `closed` and on fork PRs): pinned app, `git fetch` of the head SHA, `python -m tools.erd_html "$BASE_SHA" "$HEAD_SHA" --out site --comment-out comment.md --url <Pages URL>`, uploads `site` and `comment.md` as one artifact.
  - `publish` (`contents: write`, `pull-requests: write`, needs `build`): runs **no** `.app` Python. Checks out `gh-pages` (create an orphan branch if missing), validates the PR number as digits only, replaces `pr/<n>/` with the artifact's files, regenerates the root index by running only `git` and shell, commits and pushes, then posts or updates the `<!-- erd-preview -->` comment from `comment.md` (same find-and-patch pattern as `review.yml`).
  - `cleanup` (on `closed`, `contents: write`, `pull-requests: write`): removes `pr/<n>/`, pushes, and updates the comment to "ERD preview removed."
  - If a build produced no page (comment only), `publish` removes any older `pr/<n>/` so a stale preview never lingers.
  - The root index lists only `PR #<n>` and the short head SHA, taken from `pr/<n>/head.txt` (digits and hex only, written by `publish` from the event), so `publish` builds `index.html` with plain shell, no app code and no PR text. `publish` and `cleanup` share the concurrency group `erd-preview-publish` (`cancel-in-progress: false`), so two PRs never race on `gh-pages`.

- [ ] **Step 1: Write failing workflow tests** in `tests/test_workflows.py` (same style as the existing ones):
  - `erd-preview` is in the trusted-workflow list: only `pull_request_target`, `branches == ["main"]`.
  - Actions pinned to commit SHAs (the existing parametrized test covers it once the file exists).
  - `build` has `permissions == {"contents": "read"}` and runs the pinned app (reuse `test_a_job_that_runs_tools_runs_the_pinned_app`'s helper).
  - Only `publish` and `cleanup` hold `contents: write`, and neither contains `.app`, `PYTHONPATH` or `python -m tools`.
  - No checkout takes a ref from the event (existing test); the `gh-pages` checkout uses the literal `gh-pages`.
  - The PR number is validated with a digits-only pattern before being used in a path.
- [ ] **Step 2: Run** `python -m pytest -q tests` in the models clone. Expected: FAIL.
- [ ] **Step 3: Write the workflow** to the interface above.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Open the PR** in the models repository. The PR text states it adds a workflow with `contents: write`, which needs DA approval, and that it needs `app.pin` at a release containing Tasks 1 to 9 (move the pin in a separate PR per `docs/releasing.md`).
- [ ] **Step 6: Admin step after merge:** enable Pages (source `gh-pages`, root). Open a test PR that changes one model file and confirm: the comment with the link appears, the page opens at `https://rdaudt-dm-poc.github.io/data-models-catalog/pr/<n>/`, closing the PR removes the folder and updates the comment.

---

## Self-review

- **Spec coverage:** scope selectors, depth, limits, index and embedding rules (4); banner, name-only boxes and unloaded-search (7); scope flags (8); link in own comment (7, 9); changed plus neighbours, marks incl. breaking (2, 3); model or area browsing (7 browse mode); pan/zoom/drag/fit/layouts (6); one JSON/format source (1); reusable renderer (5, 6); impact on page and missing lineage note (4); ghosts and renames (1, 2); model switcher (6); no preview on failed validation, no changes, forks (7, 9); cleanup on close and stale removal (9); security rules (5, 9); docs and pin move (8, 9).
- **Open for the builder, as the spec says:** visual design, JS structure, large-model responsiveness beyond the 500-node layout test, Pages and branch settings.
- **Call made beyond the spec:** the Pages root index shows only PR numbers and short SHAs and is built in shell by the write job, so no app code or PR text runs there.
