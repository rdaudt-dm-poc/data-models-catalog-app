# ERD editor (phase 2) Implementation Plan

**Status (checked 2026-12-27):** Built (v0.7.0). Checkboxes below were not ticked during the work.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local two-panel ERD editor: a form (plus raw YAML per table) over the model files on the left, a live read-only diagram on the right, started by a command or from the assistant.

**Architecture:** A standard-library `ThreadingHTTPServer` on `127.0.0.1` serves one page and a small JSON API. Edits are pure functions over the `{path: text}` file maps the tools already use (`tools/erd_edit.py`), validated with `model_errors` and written to the working tree. The diagram is rebuilt with `build_diagram(base, working)` and pushed to the page by server-sent events; the page reuses `erd.js` and `layout.js` through a new `ErdViewer` API.

**Tech Stack:** Python 3 stdlib + PyYAML + jsonschema (already in `requirements.txt`), vanilla JS, pytest, node for pure-JS tests. No new dependencies, no build step.

**Spec:** `docs/superpowers/specs/2026-12-13-erd-editor-design.md`

## Global Constraints

- No new dependencies; no JS build step; the page is one self-contained HTML document.
- Rules come only from `tools.validate`, `tools.check_parse`, `tools.diff_classify`; nothing is re-implemented in JS or Python.
- Scope limits are the constants in `tools/erd_scope.py` (`WARN_AT` 150 asks to confirm, `HARD_CAP` 1500 refuses, `DETAIL_BELOW` 100).
- Serve on `127.0.0.1` only; reject any request whose `Host` is not `127.0.0.1:<port>` or `localhost:<port>`; reject a request with an `Origin` that is not the same origin; POST bodies must be `application/json`.
- The editor never runs git except read-only (`merge-base`, `rev-parse`, `ls-tree`, `cat-file`, `diff`); it never commits, branches or opens a PR.
- Positions never enter the models repository.
- The working tree must never be left holding a file that fails `model_errors` because of an edit the editor made.
- Interpreter paths in docs and skills: `.venv/Scripts/python` (Windows), `.venv/bin/python` (macOS, Linux).
- Merging changes to `tools/`, `authoring/` says so in the PR (they reach the models repo only through an `app.pin` move; see `docs/releasing.md`).

## Review Focus

Failure modes the spec implies that no single feature task would otherwise exercise. Each has a test in the task named in brackets.

- A table or column name with `<`, `</script>`, quotes or `__proto__` in the user's own files must not break the page or the JSON stream. [Task 5]
- The user edits a file in an editor outside the tool while the server runs, including a half-saved file that does not parse: the page keeps its last good diagram and shows the error, never crashes. [Task 3]
- Deleting a table that other tables reference, or a column that is a key or in a relationship: the edit is rejected with a message naming what still refers to it, and nothing is written. [Task 1]
- Two edits arrive at once (two quick keystrokes, or the assistant writing while the user edits): neither is lost and no file is half-written. [Task 2]
- A file with CRLF line endings (this repository's Windows checkout) and a file the editor did not change: unchanged files are never rewritten, and a rewritten file keeps its own line ending. [Task 1]
- A scope that matches more than `WARN_AT` tables or fewer than one: the start screen shows the limit message instead of an empty or frozen page. [Task 4]
- A web page in another browser tab calling `http://127.0.0.1:<port>/api/...` is refused. [Task 4]

---

## File structure

| File | Responsibility |
|---|---|
| `tools/erd_edit.py` (create) | Pure edit operations over `{path: text}`; validation of the result; no disk |
| `tools/erd_session.py` (create) | One session: working tree I/O, base files from git, scope, diagram building, change detection, layout store |
| `tools/erd_server.py` (create) | HTTP handler, API routes, SSE stream, request checks |
| `tools/erd_editor.py` (create) | CLI: `python -m tools.erd_editor`; starts the server, opens the browser |
| `tools/erd_assets/editor.html`, `editor.css`, `editor.js` (create) | Editor page: start screen, form, raw YAML, hand-off, live updates |
| `tools/erd_assets/erd.js` (modify) | Expose `ErdViewer` (`setDiagram`, `getPositions`, `setPositions`, `onMove`) without changing viewer behaviour |
| `tools/erd_html.py` (modify) | `render_editor_page` shares `_asset`/`embed_json` with `render_page` |
| `authoring/skills/erd-editor/SKILL.md` (create) | Launch the editor from the assistant and take the hand-off |
| `authoring/skills/model-change/SKILL.md`, `authoring/CLAUDE.md` (modify) | Offer the editor; list the new skill |
| `tests/test_erd_edit.py`, `test_erd_session.py`, `test_erd_server.py`, `test_erd_editor_js.py` (create); `tests/test_skills.py`, `tests/test_erd_html.py` (modify) | Tests |
| `docs/erd-editor.md` (create), `docs/erd-viewer.md`, `CLAUDE.md` (modify) | Docs |

Tests use the sample models in `tests/fixtures/models/` (model `models/sqlserver/AdventureWorks2019`, 91 objects, manifest prefix `aw2019`; ids look like `sqlserver.aw2019.sales.sales_order_header`) and a `tmp_path` copy of them where a test writes.

---

### Task 1: Edit operations (`tools/erd_edit.py`)

**Files:**
- Create: `tools/erd_edit.py`
- Test: `tests/test_erd_edit.py`

**Interfaces:**
- Consumes: `tools.validate.model_errors(files, platforms=None) -> list[str]`, `tools.layout.model_dir/load_models/load_manifests/file_stem`, `tools.platforms.load_platforms`.
- Produces:
  - `class EditError(Exception)`: the message is safe to show to the user.
  - `apply_edit(files: dict[str, str], edit: dict) -> dict[str, str | None]`: returns only the paths that change, text for written files, `None` for deleted ones. Never mutates `files`. Raises `EditError` when the edit is malformed, refers to something missing, or when the edited model folder has any `model_errors` message that it did not have before the edit (the error text lists up to 5 such messages).
  - `dump(data: dict, like: str | None) -> str`: `yaml.safe_dump(data, sort_keys=False, allow_unicode=True)`, with the line ending of `like` (CRLF if `like` contains `\r\n`, else LF).
  - Edit dicts, all with `"op"`: `add_table` (`model` folder, `schema`, `name`, `kind`, `description`, `owner`, `columns` ≥ 1 column dicts, `primary` list of names, optional `area`), `delete_table` (`id`), `set_table` (`id`, `fields` from `description`, `owner`, `logical_name`, `schema`, `name`), `add_column` (`table`, `column`), `update_column` (`id`, `fields`), `delete_column` (`id`), `add_relationship` (`table`, `to`, `columns` mapping, `cardinality`, `identifying`), `update_relationship` (`id`, `fields`), `delete_relationship` (`id`), `set_table_yaml` (`id`, `text`).
  - A column dict has `name`, `type`, `nullable`, `description`, `logical_name`, `classification`, `pk`.

Decisions: new ids follow the platform guidance (`sqlserver.<prefix>.<schema snake_case>.<object snake_case>`; a column id is the table id + `.` + snake_case column name; a relationship id is `<platform>.<prefix>.rel.<source object>__<target object>`); an id that already exists gets a numeric suffix. A rename in `set_table`/`update_column` keeps the id. `set_table` with a new `schema`/`name` moves the file to the name `file_stem` gives (old path `None`, new path text). `add_table` copies `physical.service` and `physical.database` from a sibling table of the model, and adds the id to the manifest area when `area` is given. `delete_table` also removes its id from every manifest area. `delete_column` also removes the name from `keys.primary`, `keys.unique` and `indexes`, and is rejected if a relationship column mapping of any table in the model still names it. `delete_table` is rejected while another table has a relationship or `depends_on` to it. A file whose parsed data is unchanged is not in the result.

- [ ] **Step 1: Write the failing tests** in `tests/test_erd_edit.py`, using a fixture helper `files()` that returns `working_files(Path("tests/fixtures"))`:
  - `test_dump_round_trips_every_fixture_file` (LF-normalised text of every fixture file equals `dump(yaml.safe_load(text), None)`; this pins the serializer to the repo's file style).
  - `test_dump_keeps_crlf` (`dump(d, "a\r\nb")` has only `\r\n`).
  - `test_add_column_writes_only_that_file`: after `add_column` on `sqlserver.aw2019.dbo.aw_build_version`, `result` has exactly one key, the table's path, and the new column has id `...aw_build_version.<snake>` and a `physical` block with the given name, type, nullable.
  - `test_update_column_rename_keeps_id`; `test_delete_column_removes_it_from_primary_key`; `test_delete_column_in_relationship_is_rejected_and_names_the_table`.
  - `test_add_table_creates_file_named_by_file_stem` (path `models/sqlserver/AdventureWorks2019/Sales.Widget.yaml`, passes `model_errors`, id starts `sqlserver.aw2019.sales.`); `test_add_table_adds_to_area` (manifest path in the result).
  - `test_delete_table_referenced_by_another_is_rejected` (use a table with inbound relationships; message names the referring file); `test_delete_unreferenced_table_removes_file_and_area_entry`.
  - `test_set_table_rename_moves_file_and_keeps_id`.
  - `test_add_and_delete_relationship`; `test_relationship_to_unknown_table_is_rejected`; `test_relationship_to_other_model_is_rejected`.
  - `test_set_table_yaml_replaces_file`; `test_set_table_yaml_with_bad_yaml_or_changed_id_is_rejected`.
  - `test_edit_that_changes_nothing_returns_empty`; `test_existing_errors_do_not_block_an_unrelated_edit` (break another file's YAML in `files`, then add a column elsewhere: succeeds).
  - `test_unknown_op_or_missing_field_raises_edit_error`.
  - `test_hostile_names_are_data` (a column name `</script><img src=x>` and `__proto__` is stored verbatim, and fails or passes only by `model_errors`).
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_erd_edit.py -q`. Expected: FAIL, module not found.
- [ ] **Step 3: Implement** the interfaces above in `tools/erd_edit.py`. Validate by running `model_errors` on the files of the edited model folder only (before and after) and failing on messages that are new. Resolve an `id` to its file by loading every table file of the model folder.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** (`feat: ERD editor edit operations`).

### Task 2: Session (`tools/erd_session.py`)

**Files:**
- Create: `tools/erd_session.py`
- Test: `tests/test_erd_session.py`

**Interfaces:**
- Consumes: `erd_edit.apply_edit/EditError`; `tools.preview.working_files(root)`; `tools.check_parse.model_files(ref, repo)`; `tools.erd_data.build_diagram`; `tools.erd_scope.Scope` and its errors; `tools.impact.LINEAGE`, `tools.lineage.FileLineage`; `tools.validate.model_errors`; `tools.check_parse.parse_errors`.
- Produces `class Session`:
  - `Session(root: Path, base_ref: str | None = None)`; the base files are read once: `git merge-base <base_ref or "origin/main" falling back to "main"> HEAD`, then `model_files(fork_point, root)`; if no ref resolves, base = the working files at start and `notes` says so.
  - `models() -> list[dict]`: per model folder `{"key", "platform", "areas": {name: [ids]}, "tables": int}`; read from the working files.
  - `set_scope(spec: dict) -> None`: `spec` has `model`, `tables` (patterns), `areas`, `whole_model` bool, `depth` int, `allow_large` bool; builds a `Scope`; raises the `erd_scope` error unchanged (the server turns it into a message).
  - `diagram() -> dict`: `build_diagram(base, working, lineage=..., title=model key, scope=...)`; if the working files do not parse or fail `model_errors` it returns the last good diagram plus `"problem": "<first 5 messages>"`; never raises for file problems.
  - `edit(edit: dict) -> dict`: under a lock: re-read the working files, `apply_edit`, write each changed path atomically (write a temp file in the same folder, then `os.replace`; delete for `None`), keeping the file's own line ending, remember the written content hash so the watcher ignores it, return `{"changed": [paths]}`. Raises `EditError`.
  - `poll() -> bool`: True when the working files differ from the last seen state because of something other than this session's own writes.
  - `changed_files() -> list[str]`: paths whose working text differs from base.
  - `layout_get() -> dict`, `layout_put(model: str, positions: dict[str, [x, y]]) -> None`: stored in the file `git rev-parse --git-path erd-layout.json` names for `root` (never tracked, so no ignore entry is needed); keyed by model folder, then table id; unknown ids are dropped on read; a corrupt file reads as `{}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_erd_session.py` against a `tmp_path` git repo made from `tests/fixtures/models` (fixture helper: copy, `git init`, commit, branch `main`):
  - `test_models_lists_the_fixture_model_with_areas_and_count`.
  - `test_diagram_marks_nothing_when_unchanged_and_marks_an_added_column_after_edit`.
  - `test_edit_writes_file_and_keeps_crlf_of_untouched_files` (compare bytes of every other file before and after).
  - `test_poll_ignores_own_writes_but_sees_outside_changes`.
  - `test_unparsable_outside_change_keeps_last_good_diagram_and_reports_problem` (write `a: [` into a table file).
  - `test_concurrent_edits_both_land` (two threads add different columns to the same table; both columns exist after).
  - `test_base_falls_back_to_main_then_to_working_files`.
  - `test_scope_over_warn_limit_raises_needs_confirmation`; `test_allow_large_loads_it`.
  - `test_changed_files_lists_edited_paths_only`.
  - `test_layout_round_trip_drops_unknown_ids_and_survives_corrupt_file`, and `test_layout_file_is_inside_git_dir` (not in the work tree: `git status --porcelain` stays empty).
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_erd_session.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `Session`. Cache the parsed base; rebuild the working side on every `diagram()` call (the spec accepts this cost; keep the lineage object loaded once with the `erd_html._lineage` approach).
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** (`feat: ERD editor session`).

### Task 3: Server and API (`tools/erd_server.py`)

**Files:**
- Create: `tools/erd_server.py`
- Test: `tests/test_erd_server.py`

**Interfaces:**
- Consumes: `Session` (Task 2); `erd_html.render_editor_page(diagram_or_none)` (Task 5 supplies the template; here the server calls it through `page_factory: Callable[[], str]` so this task is testable alone).
- Produces: `make_server(session: Session, page_factory, port: int = 0) -> ThreadingHTTPServer` bound to `127.0.0.1`; `serve(session, page_factory, port=0, open_browser=True) -> int`. Routes (JSON in and out):
  - `GET /` the page. `GET /api/models` → `{"models": session.models()}`.
  - `POST /api/scope` body is the `spec` → `{"diagram": ...}`; scope errors come back as HTTP 422 `{"error": "<message>", "kind": "needs_confirmation" | "too_large" | "empty" | "scope"}`.
  - `GET /api/diagram` → `{"diagram": ..., "changed_files": [...]}` (problem included when present).
  - `POST /api/edit` body is an edit dict → `{"diagram": ..., "changed_files": [...]}`; `EditError` → 422 `{"error": message}` and nothing written.
  - `GET /api/layout`, `PUT /api/layout` (`{"model": ..., "positions": {...}}`).
  - `GET /api/events`: `text/event-stream`; sends `event: changed` with `data: {}` when `session.poll()` is true (poll every 1 second in one background thread) and after every successful edit, and a comment line `:` every 15 seconds. The page then fetches `/api/diagram`.
  - Every request: reject (403) a `Host` that is not `127.0.0.1:<port>` or `localhost:<port>`, and an `Origin` header that is present and not `http://<that host>`; POST/PUT reject (415) a content type other than `application/json`. Responses carry `Cache-Control: no-store`; JSON is written with `erd_html.embed_json`-style escaping so a `</script>` in a name cannot appear raw.

- [ ] **Step 1: Write the failing tests** in `tests/test_erd_server.py` (start `make_server` on port 0 in a thread over a `tmp_path` session; use `http.client`):
  - `test_page_is_served_and_models_listed`; `test_scope_then_diagram_has_nodes`.
  - `test_edit_updates_diagram_and_marks_added_column`; `test_rejected_edit_returns_422_and_writes_nothing`.
  - `test_scope_over_limit_is_422_with_kind` (spec for the whole model after lowering `erd_scope.WARN_AT` with `monkeypatch`).
  - `test_foreign_host_header_is_403`; `test_foreign_origin_is_403`; `test_text_plain_post_is_415`.
  - `test_events_stream_announces_an_outside_edit` (read the stream until `event: changed` after rewriting a file, within 5 seconds).
  - `test_half_saved_file_keeps_serving_last_good_diagram_with_problem`.
  - `test_hostile_names_never_appear_raw_in_responses` (a column named `</script>` is escaped in the body bytes).
  - `test_binds_to_loopback_only` (`server.server_address[0] == "127.0.0.1"`).
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_erd_server.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** with `http.server` (`ThreadingHTTPServer`, `daemon_threads = True`). One shared `threading.Event`-based notifier feeds the event streams; `poll()` is called only by the single poller thread.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** (`feat: ERD editor server`).

### Task 4: CLI (`tools/erd_editor.py`)

**Files:**
- Create: `tools/erd_editor.py`
- Test: `tests/test_erd_editor_cli.py`

**Interfaces:**
- Consumes: `Session`, `serve`, `erd_html.render_editor_page`, `tools.paths.models_root/pin_warning`.
- Produces: `python -m tools.erd_editor [--model M] [--table P ...] [--area A ...] [--depth N] [--allow-large] [--base REF] [--port N] [--no-browser]`. With `--model` (and optional table/area/depth) the scope is set before the page opens and the page skips the start screen; without it the start screen shows. Prints one line `ERD editor: http://127.0.0.1:<port>/` and flushes it (the assistant reads this line); prints the `pin_warning` to stderr if there is one; exit 2 with a message for a bad scope (`erd_scope` errors) or a missing models folder; Ctrl+C exits 0.

- [ ] **Step 1: Write the failing tests:** `test_prints_the_url_line_and_serves` (run `main(["--port", "0", "--no-browser"])` in a thread with a `tmp_path` repo through `DMC_MODELS_ROOT`; the URL line is captured with `capsys`); `test_bad_model_exits_2_with_message`; `test_scope_flags_preselect` (the first `/api/diagram` has nodes without a `/api/scope` call); `test_over_limit_scope_without_allow_large_exits_2`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_erd_editor_cli.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `main(argv=None) -> int`; open the browser with `webbrowser.open` unless `--no-browser`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** (`feat: ERD editor command`).

### Task 5: Page, renderer API and the editor UI

**Files:**
- Modify: `tools/erd_assets/erd.js`, `tools/erd_html.py`
- Create: `tools/erd_assets/editor.html`, `editor.css`, `editor.js`
- Test: `tests/test_erd_html.py` (modify), `tests/test_erd_editor_js.py` (create)

**Interfaces:**
- Consumes: the API of Task 3; `layout.js` functions.
- Produces:
  - In `erd.js`: `window.ErdViewer = { setDiagram(diagram, {keepView: true}), getPositions() -> {id: [x, y]}, setPositions(map), onMove(callback(map)) }`. The viewer still starts itself from `#erd-data` when that element exists (the viewer page is unchanged byte for byte in behaviour); `setDiagram` re-renders keeping positions of ids that still exist, the current zoom/pan, the layout choice and the selection; `onMove` fires after a drag ends, debounced to once per 500 ms.
  - `erd_html.render_editor_page() -> str`: assembles `editor.html` with `{{CSS}}` (`erd.css` + `editor.css`) and `{{JS}}` (`layout.js`, `erd.js`, `editor.js`), CSP `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; form-action 'none'; base-uri 'none'`. The page body is a left column (about 25% width) and the diagram (about 75%).
  - `editor.js` behaviour: **start screen** (shown when `/api/diagram` says no scope): lists models from `/api/models`, offers table pattern, subject area pick, whole model, depth 0–3, and shows the limit message from a 422 inline (with a "load anyway" button for `needs_confirmation`, which resends with `allow_large`); **left panel**: table list with the diagram marks beside each name, a form per table (table fields, column rows with name/type/nullable/pk/classification/description, relationship rows with target picker from the model index, column mapping and cardinality), add and delete buttons for tables, columns and relationships, and a "YAML" toggle per table that shows the file text, saves through `set_table_yaml` on blur; every field change posts one edit (debounced 400 ms for typing), shows the 422 message beside the field and keeps the typed value until it is accepted or changed; **live updates**: `EventSource("/api/events")`, then fetch `/api/diagram` and call `ErdViewer.setDiagram`; a field with an unaccepted edit is marked "conflict" instead of being overwritten when an outside change arrives; **layout**: on load, `GET /api/layout` then `ErdViewer.setPositions`; `onMove` sends `PUT /api/layout`; **hand-off**: a "Propose this change" button opens a panel listing `changed_files` and a ready-to-copy instruction ("Open a draft pull request for my model changes in the working tree, using the models workflow"), with a Copy button; **problem banner**: shows `problem` when the diagram response has one. All text reaches the DOM through `textContent`.
  - Pure helpers in `editor.js` exported with the same `module.exports` guard as `layout.js`: `editFromField(kind, ids, value)` (builds the edit dict for a form change), `mergeConflicts(pending, incoming)`.

- [ ] **Step 1: Write the failing tests:**
  - `tests/test_erd_html.py`: `test_editor_page_has_the_connect_src_csp_and_no_data_slot`; `test_editor_page_embeds_all_three_scripts`; `test_viewer_page_is_unchanged_by_the_viewer_api` (existing tests keep passing).
  - `tests/test_erd_editor_js.py` (node, same skip rule as `tests/test_erd_layout_js.py`): `editFromField` returns the expected dict for each of `add_column`, `update_column`, `delete_column`, `add_relationship`, `set_table`; `mergeConflicts` keeps a pending field and takes every other incoming value; both reject `__proto__`/`constructor` ids without polluting `Object.prototype`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_erd_html.py tests/test_erd_editor_js.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the renderer API first (no behaviour change for the viewer), then `render_editor_page`, then `editor.js`/`editor.css`/`editor.html`. Wire `erd_editor` to pass `render_editor_page` as the `page_factory`.
- [ ] **Step 4: Run** the new tests and the existing `tests/test_erd_html.py`, `tests/test_erd_layout_js.py`. Expected: PASS.
- [ ] **Step 5: Browser check** (there is no automated DOM test today, and this task adds the most DOM code; do it by hand with the `run` skill or the Chrome tools): from a scratch copy of `tests/fixtures`, run `DMC_MODELS_ROOT=<copy> .venv/Scripts/python -m tools.erd_editor`, then confirm in the browser: start screen lists AdventureWorks2019; loading `HumanResources.Employee*` shows the diagram in the right 3/4; adding a column shows `+` on the diagram and in the list within about a second and changes the file on disk; an invalid type name shows the message and writes nothing; editing a file in a text editor updates the diagram; dragging a table, restarting, restores the position; a table named `</script><img src=x>` renders as text; the Propose panel lists the edited file. Note the result in the PR description.
- [ ] **Step 6: Commit** (`feat: ERD editor page`).

### Task 6: Assistant skill and model-change offer

**Files:**
- Create: `authoring/skills/erd-editor/SKILL.md`
- Modify: `authoring/skills/model-change/SKILL.md`, `authoring/CLAUDE.md`, `tests/test_skills.py`

**Interfaces:**
- Consumes: the CLI of Task 4 (prints `ERD editor: <url>`).
- Produces: a skill named `erd-editor` whose description starts `Use when` and covers asking to open, show or edit models in the ERD editor or on a diagram.

Content to settle (follow the format and tone of `authoring/skills/model-change/SKILL.md` and `start-session`; name no rule id): pick the model and a scope from what the person said (table patterns, a subject area) or leave it to the start screen; run `python -m tools.erd_editor` with the right interpreter in the background, wait for the `ERD editor: ` line, give the person the URL in plain words; say that edits are saved to their files as they go and that nothing is sent to the data architects until they ask; when the person asks to propose the change, treat the files as the draft and continue with the existing `open-model-pr` flow (agreement on the design and explicit confirmation before publishing still apply); stop the server only if the assistant started it, by its process id, when the person is done. `model-change` gets one short paragraph in its "Understand the need" step offering the editor for structural changes the person wants to see; `authoring/CLAUDE.md` gets a row in the skill table.

- [ ] **Step 1: Write the failing tests** in `tests/test_skills.py`: add `"erd-editor"` to `AUTHORING` (this runs the existing front-matter, no-rule-id, tool-exists and CLAUDE.md-names-it checks); `test_erd_editor_skill_runs_the_command_and_waits_for_the_url_line` (text contains `python -m tools.erd_editor`, `ERD editor:`, `open-model-pr`); `test_model_change_offers_the_editor`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_skills.py -q`. Expected: FAIL.
- [ ] **Step 3: Write** the skill and the two edits.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** (`feat: ERD editor skill`).

### Task 7: Docs

**Files:**
- Create: `docs/erd-editor.md`
- Modify: `docs/erd-viewer.md` (one pointer sentence), `CLAUDE.md` (the repo's: add `erd_editor` to the `tools/` row only if it lists tools; otherwise leave)

`docs/erd-editor.md` covers, in plain words: what it is and that it is optional; how to start it (command, flags, from the assistant); the start screen and limits; what the form edits and what needs the YAML toggle; saving and the marks (against `origin/main`, falling back to `main`); where positions are kept (inside the git folder, per clone); the hand-off to the assistant; the localhost-only rule; known limits (rebuild cost grows with the loaded scope; only fields in the form are edited by form; files are rewritten in the repo's standard YAML style, so comments in a model file are lost when the editor rewrites that file). Say which parts were run and which were not, as `docs/erd-viewer.md` does.

- [ ] **Step 1:** Write the document from the code as built; run each command line shown in it once and fix the text to what happened.
- [ ] **Step 2:** Run the whole suite: `.venv/Scripts/python -m pytest -q`. Expected: all pass (about 2 minutes).
- [ ] **Step 3: Commit** (`docs: ERD editor`).

---

## Self-review

- **Spec coverage:** decision 1 (command, localhost) Tasks 3–4; 2 (start screen, flags, stubs) Tasks 2, 4, 5 (stubs come from `build_diagram`'s pruning of edges to unloaded tables, exercised in Task 2 by adding a relationship to a table outside the scope); 3 (form + YAML toggle) Tasks 1, 5; 4 (autosave on valid, last good diagram on invalid) Tasks 1–3; 5 (marks vs base) Task 2; 6 (silent reload, conflict field) Tasks 3, 5; 7 (layout local) Task 2; 8 (hand-off) Tasks 5, 6; 9 (live updates) Task 3; 10 (skill and offer) Task 6. Docs and tests in Task 7 and per task.
- **Calls made by this plan, not the spec:** the layout file lives in the git folder (`git rev-parse --git-path`), because the models repository's `.gitignore` is not in this repository; the server also refuses non-JSON POSTs; saving uses PyYAML's standard dump, which reproduces every fixture byte for byte (checked) but drops comments in a rewritten file; deleting something that is still referenced is rejected instead of cascading; `add_table` needs at least one column and a primary key.
- **Deferred on purpose:** automated browser tests (Task 5 has a manual check and node tests of the pure helpers); the phase 3 chat; a version tag and `app.pin` move (see `docs/releasing.md` after merge).
