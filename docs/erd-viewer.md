# ERD viewer

An interactive entity relationship diagram (ERD) of the models, as one HTML file.
It has two uses: a preview of a pull request in the models repository (the change
drawn on the diagram), and browsing the models as they are. Both come from
`python -m tools.erd_html`.

The command line, the scope limits and the page itself are code in this repository
and were run for this document. The `erd-preview` workflow that publishes the page
for a pull request is in the models repository. It was checked end to end on pull
request #99 of the demo (open, preview, close, cleanup). The fork rule was not
checked.

To change tables and relationships on the diagram instead of only looking, see
`docs/erd-editor.md`.

The viewer is read-only. It reads the model YAML, each `model.yaml`,
`lineage/lineage.json` and the data catalog (`catalog/columns.json`), and nothing else.
It never blocks a pull request.

**Data classification.** When the catalog is readable, columns show their level and
category from it, as text: `[Confidential · Contact]`, `[Restricted · PaymentCard]`. A
table's title shows its highest level when that is Confidential or Restricted. Public and
Internal columns with no category stay unmarked. `[?]` means the catalog does not list the
column (new, renamed or missing from the export), which is not the same as no personal
data. Click a table to see every column's classification in the side panel. The
**Data classification** checkbox in the toolbar turns the tags off, and the legend gives
the export date. Without a catalog the legend says so. Nothing is predicted here: the
predictions for new columns are in the AI review. In a pull request preview the catalog is
read from `main`, because the workflow runs in a checkout of `main`, never from the
pull request.

## Run it locally

The tools work on the models repository you run them in, or `DMC_MODELS_ROOT`
(see `tools/paths.py`). The examples below use the sample models in
`tests/fixtures/` and write to a folder outside the repository. Replace `OUT` with a
folder of your choice. On macOS and Linux the interpreter is `.venv/bin/python`.

### Browse mode

    DMC_MODELS_ROOT=tests/fixtures .venv/Scripts/python -m tools.erd_html \
      --model models/sqlserver/AdventureWorks2019 \
      --table 'HumanResources.Employee*' --out OUT/employee

This loads the tables whose `schema.name` matches the pattern and one hop of
neighbours: 15 of the model's 91 objects. It writes `OUT/employee/index.html`.

Browse mode compares the working tree with itself, so every table is unchanged and
nothing is marked as added, changed or removed. It reads the files on disk, not git.

More examples, all run against the same model:

    # a subject area from model.yaml, two hops of neighbours (50 of 91 loaded)
    ... --model models/sqlserver/AdventureWorks2019 --area HumanResources --depth 2 --out OUT/hr

    # just the matching tables (3 loaded)
    ... --model models/sqlserver/AdventureWorks2019 --table 'HumanResources.Employee*' --depth 0 --out OUT/exact

    # the whole model, with no table or area (91 loaded)
    ... --model models/sqlserver/AdventureWorks2019 --out OUT/all

`--model` takes the model folder, or its end (`AdventureWorks2019`). It cannot be
combined with `BASE HEAD`, `--comment-out` or `--url`.

### PR mode

    python -m tools.erd_html BASE HEAD --out OUT/pr [--comment-out FILE] [--url URL] [--depth N]

Run it in a git repository. `BASE` and `HEAD` are branch names or commit ids; the
comparison starts at their fork point (`git merge-base`), as the other checks do. The
files are read from git objects, not from the working tree. The scope is the objects the
change touched plus one hop of neighbours. `--depth N` (0 to 3) changes the hops.

Example, in a scratch repository holding the sample models, with one column type
changed on a branch:

    python -m tools.erd_html main feat --out OUT/pr \
      --comment-out OUT/comment.md \
      --url https://<org>.github.io/<models-repo>/pr/42/

It loaded 3 of 91 objects ("changed + 1 hop") and wrote `OUT/pr/index.html`. With
`--depth 2` it loaded 7. `--table`, `--area` and `--allow-large` are browse-mode flags
and are refused here.

### Opening the page

Open `index.html` in a browser. The page needs no server and loads nothing from the
network. If your browser refuses `file://` pages in your setup, serve the folder and
open the address it prints:

    cd OUT/employee && python -m http.server 8000
    # then http://localhost:8000/index.html

## What the page shows

- Tables and views as boxes with their columns, primary keys marked, relationships
  as crow's-foot lines and view dependencies (`depends_on`) as edges. A target that
  cannot be found is drawn as a dashed box labelled "outside scope".
- The change, in PR mode: added (`+`), changed (`~`) and removed (`-`) tables,
  columns and relationships, and a breaking mark from `diff_classify`. Every mark is
  a symbol and a word as well as a colour. Removed items are drawn as dashed ghosts.
  A renamed item is drawn once, at its new name.
- A toolbar: a model switcher (when more than one model is shown), Show
  (Changed only, With neighbours, All loaded), Layout (Left to right, Top down, Grid,
  By subject area), Fit, and a search box. In browse mode nothing is changed, so
  "Changed only" and "With neighbours" are disabled and the page shows all loaded
  tables. Search also finds tables that exist in the model but are not loaded, and
  says to widen the scope.
- A banner that states the scope and the counts, for example
  `changed + 1 hop · 3 of 91 tables loaded · showing 7 (4 shown only as outlines)`.
  Outline-only boxes are tables outside the loaded scope that a loaded table points
  to; they are drawn dashed with the label "outside scope" and carry no columns.
- Pan by dragging the background, zoom with the wheel, drag a table to move it.
  Positions last for the visit and are not saved.
- Clicking a table opens a side list of its changes and its impact hits (from
  `lineage/lineage.json`), each reading "uses this column" or "downstream, not known
  to use it". If the lineage cannot be read, the page omits impact and
  says so.

## Scope

A scope says which objects are loaded into the page. Only loaded tables carry their
columns in the page. Every object of the model is also listed by name for search.

| Flag | Meaning |
|---|---|
| `--model DIR` | Browse mode. The model the names below resolve in. With no `--table` or `--area` it means the whole model |
| `--table PATTERN` | Case-insensitive glob on `schema.name`, such as `Sales.SalesOrder*`. Repeatable |
| `--area NAME` | A subject area from `model.yaml`. Repeatable |
| `--depth N` | Hops of neighbours around the selection, 0 to 3, through relationships and `depends_on`, in both directions. Default 1 |
| `--allow-large` | Accept more than 150 loaded tables |

The selectors are combined (a union). Neighbours beyond the depth that a loaded table
points to are drawn as stubs.

### Limits

Counted on loaded tables; stubs are not counted. They are constants in
`tools/erd_scope.py`.

| Loaded tables | Result |
|---|---|
| Up to 150 | Loads |
| Above 150, up to 1,500 | Refused unless you add `--allow-large` |
| Above 1,500 | Always refused |
| Above 100 | Loads, and the boxes show names only (columns appear when you select a table or zoom in) |
| Built page above 20 MB | No page is written (`MAX_PAGE_BYTES` in `tools/erd_scope.py`) |

The table count does not bound the page: every column of a loaded table is embedded,
so a few very wide tables can make a large page. The page size is checked after it is
built. In PR mode no page is written and the comment gives the size and points to browse
mode; in browse mode the tool prints the size on stderr and exits 2. Narrow the scope
(`--area`, `--table`, a lower `--depth`).

In PR mode the change is the scope, so 150 does not ask for confirmation; 1,500 still
applies. A pattern or area that matches nothing is an error, not an empty page.

### Choosing a scope for a large model

1. Start with a subject area (`--area`) or a table pattern for the schema you care
   about (`--table 'Sales.*'`), at the default depth of 1.
2. Look at the banner. If a few hundred tables load and you need them, add
   `--allow-large`. Past 100 the boxes show names only, which is easier to read.
3. Widen with `--depth` only when a relationship you need is drawn as a stub. Each hop
   can multiply the count: a hub table such as a person or customer table pulls in
   a large part of the model in two hops.
4. At fit zoom a diagram of 50 or more tables is dense and its text is unreadable
   until you zoom in. For reading, use a narrower scope or an area.
5. Avoid the whole model for a model with hundreds of tables. Above 1,500 it is refused.

### Exit codes

Browse mode:

| Code | Meaning |
|---|---|
| 0 | The page was written |
| 2 | A scope problem (nothing matches, no such model, depth out of range, too many tables, `--allow-large` needed), an unreadable file, a value error, invalid YAML, or a bad flag. The reason is on stderr, prefixed `erd_html:` (a bad flag gets the usage text) |
| 1 | Any other unexpected error: Python shows a traceback |

PR mode always exits 0, because the preview is advisory and a failure to build it must
not fail the workflow. Whether a page was written is in the comment text (below).

## The PR comment

The preview has its own comment, marked `<!-- erd-preview -->`. The impact comment and
`tools/impact.py` are not touched. PR mode prints the comment text, and writes it to
`--comment-out`; the `erd-preview` workflow posts it as a pull request comment. It
is one of:

- `ERD preview: <url>` when the page was built (with `--url`).
- `ERD preview built.` when the page was built and no `--url` was given.
- `No ERD preview: <reason>` otherwise. The reasons:

| Reason | When |
|---|---|
| `No model files changed.` | The model files are the same at base and head |
| `the model files do not parse: ...` | Unparseable YAML on either side |
| `the model-schema check fails: ...` | The head does not validate. No page is built from partial data |
| `No table, column or relationship changed, so there is nothing to draw.` | The change loads no table or view: only descriptions, owners or other text changed, or only the manifest (for example a subject-area move). See the note below |
| `the page would be N MB (limit 20 MB); ...` | The built page is above 20 MB. The text points to browse mode with a narrower scope |
| `... tables would load, above the limit of 1500; ...` | The change is above the hard cap. The text points to browse mode with `--table` |
| `BASE and HEAD must each be a commit id or a branch name` | A ref with other characters |
| `the preview could not be built: ...` | Any other failure, with the error type |

A pull request that changes only descriptions, owners or other text, or only the
manifest (for example moving a table to another subject area), with no change to a
table, column or relationship, produces no page, and the comment says "No table, column
or relationship changed, so there is nothing to draw." This is deliberate: the page
draws structure and marks structural changes, so the goal is "every pull request that
changes model structure gets a link".

Up to 10 reasons are listed, each cut to 300 characters, and the text is made plain
(no links, mentions or images from the PR).

## Publishing (models repository)

The page is published by the `erd-preview.yml` workflow in the models repository
(`<org>/<models-repo>`). It is not in this repository, needs a pull
request there approved by a data architect, and runs this code only at the commit
`app.pin` names.

- A build job with read-only permission runs this tool and uploads the page. A separate
  publish job, the only one with `contents: write`, runs no PR-supplied code and commits
  the page to the `gh-pages` branch as `pr/<n>/index.html`, rebuilt on each push.
- The page is at `https://<org>.github.io/<models-repo>/pr/<n>/`.
- Pull requests from forks get no preview.
- When a pull request closes (merged or not), the workflow deletes `pr/<n>/`, so
  nothing lingers or goes stale. The Pages root lists only open previews.

### One-time setup

A repository admin enables GitHub Pages once (already done for the demo): Settings, Pages, Source "Deploy from a branch",
branch `gh-pages`, folder `/ (root)`. The repository is public, so the site exposes nothing new; if it becomes private, previews
need another home.

## Test coverage

`tools/erd_assets/layout.js` (layout, scope filters, search, banner text) is tested under
node. `tools/erd_assets/erd.js`, the DOM renderer, is checked by the denylist tests (no
dangerous sinks, no markup in the assets), by hand in a browser, and, for the `ErdViewer`
API below, by `tests/test_erd_viewer_js.py` (node with a small DOM stub). In CI a missing
`node` fails the node tests; locally they are skipped.

## The `ErdViewer` API

`erd.js` also exposes `window.ErdViewer` (`setDiagram(diagram, {keepView})`, `getPositions()`,
`setPositions(map)`, `onMove(cb)`). The ERD editor page (`python -m tools.erd_editor`) uses it
to draw the diagram it fetches from its server and to save node positions. The viewer page
does not call it: it starts from the embedded `erd-data` as before.

## Security

The pull request is untrusted data, never code.

- The page is built by the pinned app's code. The tool reads
  the pull request's files as git objects and parses them as data; no PR file is executed. The workflow must
  never check the PR out into a path it runs from.
- Every name, description and type from the PR is escaped for HTML, and the embedded
  JSON escapes `<`, `>`, `&` and the line separators U+2028 and U+2029, so a name such as
  `</script>` stays text. The renderer builds the page with text nodes.
- The page is one static file with no remote scripts, stylesheets, fonts or images, so
  it works offline and cannot load anything the PR chose.
- A Content-Security-Policy in the page backs this up: `default-src 'none'`, inline
  script and style only, no forms, no `<base>`.
- The PR comment text is cleaned the same way (see above).
