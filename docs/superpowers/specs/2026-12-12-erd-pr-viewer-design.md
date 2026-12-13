# ERD viewer for pull requests (phase 1 of the ERD tool)

Status: approved. Date: 2026-12-12.

## Intent

Some people understand a data model faster as a picture than as YAML in a diff.
Developers, data engineers and data architects (DAs) work in git and GitHub, and
that stays. This adds a picture to the pull request: an interactive ERD of the
models a PR touches, with the change drawn on it, one click from the PR comment.

This is phase 1 of a larger vision, kept here so the first phase does not box in
the later ones:

1. **PR viewer** (this document): read-only, published per PR.
2. A local editor: a two-panel app (editable model on the left, live diagram on
   the right) that writes the model YAML and opens the draft PR.
3. A chat panel in the editor: the AI edits the same YAML while the user watches.

## Users

Software developers, data engineers (who do the data modeling in this
organization) and DAs. All are comfortable with git. The DA is the main reader of
this phase: they review the PR and want to see what it does to the model.

## Goals

- Every PR that changes model structure (a table, column, key or relationship) gets a
  link, in a comment of its own, to an interactive ERD of the change. A PR that changes
  only text or the manifest gets a comment saying there is nothing to draw.
- The ERD shows the changed tables, their neighbours (tables they reference or
  that reference them) and the change itself: added, changed and removed tables,
  columns and relationships are visibly marked, with the change kind
  (including "breaking" from `diff_classify`).
- The viewer can also show what the user scopes (see Scope): tables by name,
  subject areas (from `model.yaml`), or, at the user's own risk, a whole model.
  The same code serves the PR page and browsing.
- The user can pan, zoom, drag tables, fit to screen, and pick a layout.
- Everything the viewer shows comes from files this repository already defines:
  model YAML, `model.yaml`, `lineage/lineage.json`. No second model format.
- The renderer is a reusable module, so phase 2 (the editor) draws with the same code.

## Non-goals

- No editing in the viewer. No saving of dragged positions (they last for the visit).
- No change to who reviews, approves or merges, to the checks, or to the Mermaid
  ERD already in the PR comment. The new link is added next to it.
- No hosting beyond GitHub Pages. No login, no backend, no database.
- Not an ERD for non-SQL objects beyond what the platform schemas describe.
- No scope picker in the static PR page, and no PR-comment command (such as `/erd <scope>`)
  that triggers a rebuild. A wider scope is chosen in browse mode now and in the local
  editor (phase 2) later.

## Anti-goals

- A viewer that disagrees with the YAML. It reads the YAML and nothing else.
- Executing or trusting anything from the PR. The PR is untrusted data (see
  Constraints). A model with a hostile name must not run script in a reviewer's browser.
- A preview that lingers after merge or close, or that shows a stale head commit.
- A slow or cluttered page for a model with hundreds of tables: the default view
  is the change and its neighbours, not everything.
- Embedding a whole large model in a page that shows a few tables. Only tables in
  scope carry their columns in the page; the rest are a name-only index.
- A silent over-broad scope: a request for thousands of tables must warn or refuse,
  never quietly build a huge page.

## Constraints

- The workflows live in the models repository (`rdaudt-dm-poc/data-models-catalog`),
  not here. A new workflow there needs a PR approved by a DA. The code lives here and
  reaches the models repository only when `app.pin` moves (`docs/releasing.md`).
- The existing `review.yml` runs on `pull_request_target`: it runs **main's** tools
  and reads the PR's files as data, never as code. The viewer follows the same rule.
  The page is built by `app.pin`'s code from the PR's files read as git objects.
- Pushing to the Pages branch needs `contents: write`. That permission goes in its own
  job that runs no PR-supplied code, separate from the build job.
- Every name, description and type from the PR is escaped for HTML and for the
  embedded JSON. The page is a single static file with no remote scripts, so it works
  offline and cannot load anything the PR chose.
- The models repository is public, so a public Pages site exposes nothing new.
  If it becomes private, previews need a different home. This is accepted for now.
- Python 3.12, the tools' existing style (plain functions over `{path: text}` mappings,
  `tools/paths.py` for roots). No new Python dependencies unless the builder shows a need.

## Approaches considered

For the whole ERD tool:

- **A. Local app only.** Reuses the Python tools and needs no hosting. But a DA must
  check out the branch to review, which loses the review benefit. Kept as phase 2.
- **B. Hosted web app** on GitHub Pages, reading and writing through the GitHub API.
  No install, but validation, rules and impact would have to be rewritten in
  JavaScript or served from a backend, and it adds token handling. Largest build. Rejected.
- **C. Hybrid (chosen).** A read-only PR viewer first, a local editor next, a chat
  panel last, all on one renderer.

For where the PR viewer lives (decided with the user):

- **GitHub Pages, one folder per PR (`pr/<n>/`) on a `gh-pages` branch (chosen).**
  One click for everyone. Needs one extra branch and cleanup when the PR closes.
- Workflow artifact: needs login and a zip download, so reviewers would not use it. Rejected.
- A file committed in the PR: pollutes the diff and history. Rejected.

## Design

### Pieces

1. **`tools/erd_data.py`** builds the diagram data: nodes (tables and views with
   columns, keys), edges (relationships from `relationships`, and view dependencies
   from `depends_on`), and the change marks from `tools.diff_classify.classify`.
   It returns plain data that can be turned into JSON. Pure, tested.
2. **`tools/erd_html.py`** writes one self-contained HTML file: the data embedded as
   JSON, the renderer as inline JavaScript and CSS. Command line:
   `python -m tools.erd_html BASE HEAD --out DIR` for a PR, and
   `--model models/<platform>/<model> [--table P] [--area NAME] [--depth N] [--allow-large]`
   for a scoped view.
3. **The renderer** (inline JS, one file in `tools/erd_assets/`): draws tables as boxes
   with columns, relationships as crow's-foot lines, change marks as colour plus a
   text label (never colour alone). Pan, zoom, drag, fit, layout picker
   (left-to-right tree, top-down tree, compact grid, by subject area), a search box,
   a legend, a banner that states the scope and counts ("changed + 1 hop · 12 of 4,812
   tables loaded"), and a "changed only / with neighbours / all loaded" switch within
   what was loaded.
4. **Publishing**, in the models repository: a workflow, `erd-preview.yml`, on
   `pull_request_target` like `review.yml`. A build job (read-only) produces the HTML
   and uploads it as an artifact; a publish job (`contents: write`) commits it to
   `gh-pages` under `pr/<n>/index.html`, rebuilt on each push. On close it deletes the folder.
   The workflow posts and updates its own comment (marker `<!-- erd-preview -->`) with
  the link, or with why there is none. `review.yml`, `tools/impact.py` and the impact
  comment are not touched, so the two workflows never race for one comment.
  The Pages root lists open previews.
5. **`standards`-style docs**: `docs/erd-viewer.md` for how to run the command locally
   and how publishing works, and a release note in `docs/releasing.md` for the pin move.

### What the page shows

```
┌ PR #42 · sqlserver/AdventureWorks2019 · head 3f9a1c2 ─ [changed ▾] [layout ▾] [search] ┐
│                                                                                        │
│   [Department] ──<  [EmployeeDepartmentHistory ✎]  >── [Shift]                         │
│                      + ModifiedBy int  (added)                                         │
│                      ~ EndDate date→datetime2  (type widened)                          │
│                                                                                        │
│  Legend: + added  ~ changed  − removed  ⚠ breaking      Impact: 3 downstream objects   │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

Clicking a table lists its changes and its impact hits (from `tools.impact`), so the
reviewer does not have to go back to the comment.

### Scope

A scope says which objects are loaded into the page. It is the union of these selectors:

| Selector | Flag | Meaning |
|---|---|---|
| Tables | `--table PATTERN` (repeatable) | Case-insensitive glob on `schema.name`, e.g. `Sales.SalesOrder*`. |
| Subject area | `--area NAME` (repeatable) | An area from `model.yaml`. |
| Changed | (PR mode) | The objects the PR changed. |
| Whole model | `--model DIR` with no table or area | Every object in one model. At the user's own risk. |

`--model DIR` also says which model the table and area names resolve in. `--depth N`
(0 to 3, default 1) adds N hops of neighbours around the selection, in both
directions, through relationships and `depends_on`. Objects beyond the depth that
the loaded tables point to are drawn as labelled stubs.

Size limits, counted on loaded tables (stubs not counted), with starting values to
tune on real models:

- Up to **150**: loads.
- Above 150 up to **1,500**: refuses until the user adds `--allow-large`.
- Above **1,500**: always refuses, and suggests an area or a table pattern.
- In PR mode the PR's own change is the scope, so the 150 limit does not ask for
  confirmation; the 1,500 cap still applies, and a PR above it gets no preview and a
  comment that says so and points to browse mode.
- A pattern or area that matches nothing is an error that says so, not an empty page.
- Above **100** loaded tables the renderer draws name-only boxes, and shows columns
  when the user zooms in or selects a table.

What is embedded: full detail (columns, keys, marks, impact) for loaded tables only.
For every table of the affected models the page also embeds a small index (id, name,
subject area), so search can say "Sales.Foo exists but is not loaded; widen the scope".

Where scope is chosen: in the static PR page it is fixed at build time (changed plus
depth 1); in browse mode by the flags above; in the local editor (phase 2) on a first
screen that shows the table count before loading.

### Layout

Positions are computed in the browser (layered layout for the tree options). Nothing
about layout is stored in the models in this phase. `tools/layout.py` is the file-path
layout of the models folder, not diagram layout; do not confuse the two.

### Failure behavior

- If the build fails, or the PR fails `model_errors` (bad YAML, schema errors), no
  preview is built from it and the comment says why. A PR that does not validate is
  never drawn from partial data. It never blocks the PR; the preview is advisory,
  and the required checks are unchanged.
- If publishing fails, the comment says the link is missing; the Mermaid ERD in the impact comment is unaffected.
- A PR from a fork gets no preview (same rule as `review.yml`).

## Decided by the user

- Option C (hybrid), starting with the PR viewer.
- GitHub Pages, one folder per PR.
- Users: developers, data engineers, DAs. Git stays the way to propose changes.

## My calls (the user can change these)

- One self-contained HTML file per preview, no build step for the front end, and no
  JavaScript libraries unless the builder finds one worth its size. A small layered
  layout can be written in-house; if not, one vendored, pinned library (for example
  dagre) is acceptable.
- The default PR view is "changed with neighbours" (depth 1). Showing everything
  loaded is one click; loading more needs a wider scope.
- Starting limits are 150 (needs `--allow-large`), 1,500 (hard cap) and 100 (name-only
  boxes). They are constants in one place so they are easy to change.
- Views are drawn as tables marked "view", with dependency edges from `depends_on`.
- Previews are advisory: the PR check list is unchanged.
- Old previews are deleted on close; the Pages root lists only open ones.
- The preview has its own comment (`<!-- erd-preview -->`); the impact comment and
  `tools/impact.py` stay as they are.
- The URL is `https://rdaudt-dm-poc.github.io/data-models-catalog/pr/<n>/`. GitHub Pages
  is not enabled on the models repository today (checked 2026-12-12). Enabling it, with
  source branch `gh-pages`, is a one-time setup step for a repository admin, listed in
  `docs/erd-viewer.md`.
- Relationship and `depends_on` changes are diffed inside `erd_data`; `diff_classify`
  is not changed, so labels, routing and impact behave as today.
- Neighbours are one hop, in both directions, and include views through `depends_on`.
  References are resolved across every model in the repository (the build reads all
  `models/`); a target that cannot be found is drawn as a labelled stub, not an error.
- Removed tables, columns and relationships are drawn as ghosts, merged from base and
  head as `tools/erd.py` does. A renamed item is drawn once, at its new name, marked renamed.
- A PR touching several models gets one page with a model switcher, one diagram per model.
- Impact on the page uses `lineage/lineage.json` from the pinned app, as `impact` does
  in CI. If it is missing, the page omits impact and says so.

## Left to the builder

- The exact visual design: colours, fonts, box size, accessibility details, within the
  rules above (marks use shape or text as well as colour).
- The layout algorithm and the JavaScript structure.
- The JSON shape between `erd_data` and the renderer.
- Branch protection and Pages settings in the models repository, and the cleanup job.
- How a very large model (hundreds of tables) stays responsive.
- Tests: Python tests for the data and HTML escaping (including hostile names), and a
  check that the generated page loads and renders in a browser for the fixture models.
