# ERD editor

A diagram in the browser where you see tables and relationships and change them
directly. It is optional: you can keep working with the modeling assistant, or in the
YAML files, exactly as before.

## What it is and is not

- It edits the model files in your working tree, on whatever branch is checked out,
  while you type. Nothing is held back until a "save" step.
- It never runs a git write command: no add, commit, push, branch or pull request.
  Reading git (to find the base to compare with, and where to keep positions) is all it does.
- It skips no approval. A change made here is a draft in your working tree. It still
  becomes a pull request in the models repository, with the checks, the AI review and
  the data architect's decision, like any other change.
- It runs only on your own computer (see Security).

## Start it

Run it in the models repository (or set `DMC_MODELS_ROOT`; see `tools/paths.py`). The
assistant does this for you when you ask for the editor (skill `erd-editor`).

    # Windows
    .venv/Scripts/python -m tools.erd_editor [flags]

    # macOS and Linux
    .venv/bin/python -m tools.erd_editor [flags]

It prints one line on stdout, `ERD editor: http://127.0.0.1:<port>/`, once it is
listening, and opens your browser unless you pass `--no-browser`. Everything else
(warnings, errors) goes to stderr. Stop it with Ctrl+C.

| Flag | Meaning |
|---|---|
| `--model NAME` | The model to load (the folder, or its end such as `AdventureWorks2019`). Without it you get the start screen |
| `--table PATTERN` | Case-insensitive glob on `schema.name`. Repeatable. Needs `--model` |
| `--area NAME` | A subject area from `model.yaml`. Repeatable. Needs `--model` |
| `--depth N` | Hops of neighbours around the selection, 0 to 3, default 1. Needs `--model` |
| `--allow-large` | Accept more than 150 loaded tables. Needs `--model` |
| `--base REF` | What changes are marked against. Default: the fork point from `origin/main`, else from `main` |
| `--since REF` | A commit or ref: changes since it are marked ◆. Default: your own newest commit on the branch |
| `--port N` | Port, 0 to 65535. Default 0: any free port |
| `--no-browser` | Do not open the browser |

With `--model` and no `--table` or `--area`, the whole model is loaded.

Exit codes: 0 after Ctrl+C. 2 for a scope problem, a missing `models` folder, no models,
a port out of range or in use, a `--since` ref that does not exist, or a bad flag
combination; the reason is on stderr, prefixed `erd_editor:` (a bad flag gets the usage
text).

### Limits

Counted on loaded tables (stubs are not counted); the constants are in
`tools/erd_scope.py`.

| Loaded tables | Result |
|---|---|
| Up to 150 | Loads |
| Above 150, up to 1,500 | Needs your yes: `--allow-large` on the command line, the "Load anyway" button on the start screen |
| Above 1,500 | Always refused; use a narrower scope |
| Above 100 | Loads, and the boxes show names only |

### The start screen

Started without `--model`, the page lists the models with their table counts and asks
for a scope: table names or patterns, a subject area, or the whole model, plus the
neighbour depth (0 to 3). A pattern that matches nothing is reported next to the box.
"Change scope" later returns to this choice, filled in with the scope last loaded from
this screen on this page (model, kind, patterns or area, depth). After a page reload,
or when the editor was started with `--model`, there is no such scope yet: the model
is chosen and the pattern box is empty.

If the server is restarted while a page is open, the page goes back to this screen with
"The editor was restarted: choose what to load again." When the restart was noticed in
the answer to an edit, it says "your last edit was saved" too.

## What the panel does

The page has a panel on the left, about a quarter of the width and at least 20 rem, and
the diagram (the same viewer as `docs/erd-viewer.md`) on the right. The diagram's Show
filter always starts at "All loaded".

- A list of the loaded tables, with a mark for each: `+` added, `~` changed or
  renamed, `-` removed, and a warning sign for a breaking change. Marks are against
  the base, so they show what you changed since the branch left `main`. The same marks
  are on the diagram. Tables outside the loaded scope are in a collapsed read-only
  group, and edges to them are drawn dashed.
- Click a table to open its form: table fields (description, owner, logical name, schema,
  name), its columns (name, type, nullable, description, logical name,
  primary key), and its relationships (target, column pairs, cardinality, identifying).
  Add and delete columns and relationships (a new column and the first column of a new
  table take an optional description; every column needs one before review); delete asks a second time. Deleting a
  column that is part of the primary key also removes it from the key (on purpose:
  the key keeps its other columns); a column used by a relationship cannot be deleted.
- Columns show their data classification from the catalog (`catalog/columns.json`), as on
  the viewer (`docs/erd-viewer.md`): on the diagram, in the table's side panel and as a
  read-only tag on each column card. The editor never writes it: a classification is a data
  architect's decision, made in `catalog/overrides.yaml`. A column you just added shows
  `[not catalogued]` until the catalog is exported again.
- Column names must be unique in a table. The check is exact-case: `Name` and `name`
  are two different names to it, as `platform.yaml` has no case setting.
- "Add table" creates a table file in the loaded model: schema, name, kind, description,
  an owner (required) and a first column, which is the primary key unless you untick
  it. A subject area is optional; when you choose one, the table is listed in it in
  `model.yaml`. Add more columns in its form afterwards.
- "Show YAML" shows the whole file of the open table for anything the form does not
  cover. It is saved the same way as the form, and the same checks apply.
- Deleting something that is still referenced (a table that another table has a
  relationship or dependency to) is refused; remove the reference first.
- `◆` marks (and a dotted underline on the name) on tables, columns and relationships that
  differ from your own newest commit on the branch (what others pushed since, and your own
  unsaved edits), and a section `Since your last save`
  that lists them; things removed since are drawn as ghosts, except relationships. With no
  `user.email` or no commit of your own there are none, and a note says why. See `docs/co-design.md`.
- Two hand-off boxes (see below): `Open a draft pull request...` and `Save this session`
  with a `Save session` button.

An edit that would make the model fail its structure checks is refused with a message
and not written.

### File names

A table's file is named from its schema and name (the platform's file stem, for example
`HumanResources.Department.yaml`). Adding or renaming a table is refused when that name
cannot be a file on every common system:

- the characters `< > : " / \ | ? *` and control characters;
- a schema that starts with a dot, or a name that ends with a dot or a space;
- Windows device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1` to `COM9`, `LPT1` to `LPT9`,
  in any letter case) before the first dot;
- a file name (schema and name together) over 150 characters.

On Windows and macOS two names that differ only in letter case are one file. So a table
whose file would differ only in letter case from another file of the model is refused,
and so is a rename that only changes the letter case of a table's own file: do it in
two steps, renaming to another name first and then to the name in the new case.

An edit that changes several files (a rename, or a new table listed in a subject area)
is written as a whole: if a write or a delete fails part-way, every file it touched is
put back as it was, and the page reports the failure. If putting a file back fails too
(for example the disk is full or the file is open in another program), the files may be
left half changed: check with `git status` and `git diff`.

## What is saved when

- Form edits save on their own about 0.4 s after you stop typing. There is no Save
  button and no "Saved" label; the diagram changing is the sign.
- An edit that makes the model invalid is not written. The message is shown beside the
  field, the value you typed stays, and the diagram keeps the last valid state.
- If a file on disk becomes invalid (for example you or the assistant break the YAML in
  another program), the page shows a "Problem" banner and keeps drawing the last valid
  diagram. Fixing the file clears the banner. The banner names the file and gives the
  parser's message.
- In "Show YAML", text that is not valid YAML gets one plain line ("This text is not
  valid YAML."); the parser's own message is under "Details".
- Changes made to the files outside the editor are noticed within a few seconds (the
  server looks once a second) and the form and diagram update without disturbing the
  field you are typing in.
- Conflict: if you have an unsaved value in a field and the file changed under it, the
  field says "conflict: changed on disk; your unsaved value is kept". Your value stays;
  saving it overwrites the file's value.
- Saving a table file rewrites it in the repository's standard YAML style. Line endings
  (LF or CRLF) are kept. **Comments in a rewritten model file are lost.** Only the
  files an edit touches are rewritten.

### Where positions are kept

Positions of tables you drag are stored per user and per clone, outside the tracked
files: in `erd-layout.json` inside the git folder, found with
`git rev-parse --git-path erd-layout.json` (for an ordinary clone `.git/erd-layout.json`).
They never appear in `git status` and are not part of a pull request. Positions of
tables outside the current view are kept when the diagram is filtered or the scope is
changed.

When the models folder is not a git clone, positions are kept only while the editor is
open, and a note on the diagram says so; the editor never creates a `.git` folder. A
layout file that cannot be read (damaged, or nested too deeply) is ignored and the
positions start afresh. If a position cannot be sent to the server, a small notice
"The layout could not be saved." shows until the next save gets through.

## Hand off to the assistant

The panel lists the files you changed (against the base) and shows this text, with a
Copy button:

    Open a draft pull request for my model changes in the working tree, using the models workflow.

Paste it to the assistant. It runs the preview and the impact check, agrees the design
with you and asks for your confirmation before it publishes anything (skills
`model-change`, `impact-preview`, `open-model-pr`).

A second box, `Save this session` (button `Save session`), copies this line:

    Save this session to the pull request branch, using the models workflow.

The skill `co-design` then commits the session, fetches and rebases, asks for your
confirmation, pushes to the pull request branch (never a force push) and posts one
comment. See `docs/co-design.md`.

## Security

- It listens on 127.0.0.1 only.
- Every request must carry a `Host` of `127.0.0.1:<port>` or `localhost:<port>` (against
  DNS rebinding) and, if it has an `Origin`, the page's own. A cross-site request is
  refused with 403, with one exception: a top-level navigation to the page itself, so a
  link to the editor works. Writes must be `application/json`, at most 1 MiB.
- Every response forbids framing (`X-Frame-Options: DENY`, `frame-ancestors 'none'`)
  and carries `Cross-Origin-Opener-Policy: same-origin`.
- Names and descriptions from the files are drawn as text, never as markup.

## What was tested and what was not

Automated, in `tests/` (`test_erd_edit.py`, `test_erd_session.py`, `test_erd_server.py`,
`test_erd_editor_cli.py`, `test_erd_editor_js.py` and the others named `test_erd_*`):
every edit operation, session behaviour (base, layout file, polling, conflicts, invalid
files, file names, putting back a failed multi-file edit), server routes and the
Host/Origin rules, the command line, and under node both the pure helpers of the page
and its flows on a small DOM stub (no real browser). A missing `node` skips the node tests locally and fails them
in CI. The page itself (DOM, typing, drag) has no automated browser test.

Run once in a real browser (Chrome, a 1707 by 772 window), by hand, against a scratch
copy of the sample models in `tests/fixtures/` (91 tables in the whole-model scope):
the start screen and its messages; opening a table; the form and "Show YAML" with a
valid and an invalid edit; renaming, retyping, adding and deleting columns; adding,
changing, retargeting and deleting relationships; adding and deleting a table (and the
refusal to delete a referenced one); the marks; typing in long fields without losing
focus; an outside change picked up; the conflict message; a broken file on disk and its
banner; positions saved to the git folder and restored on reload; zoom and pan making
no requests; the hand-off box; hostile text in names rendering as text; the cross-site
and bad-Host refusals; reconnecting after the server was restarted; stubs being
read-only.

That run found failures, since fixed in code: the saved positions were wiped when the
Show filter changed; duplicate column names were accepted and could move a primary
key; deleting the only table named in the scope left a ghost table; a new table gave
little feedback; some messages were in technical wording. The fixes have automated
tests, but the browser run was not repeated in full after them: they are not verified in
a real browser.

A later code review found, and the code now handles, with automated tests only: a new
or renamed table whose file differed only in letter case from another file overwrote or
deleted that file on Windows; a name with a character Windows refuses left `model.yaml`
listing a table without a file; `taskkill` without `/F` did not stop the editor; a
refused request with a body could lose its answer on Windows; an infinite position made
the layout unreadable; outside a git clone a `.git` folder was created for the layout.

Not verified, or open:

- The narrow-window layout was never seen in a real browser (the tool could not resize
  the window); it was read from the CSS only. Below about 1280 px the panel is wider than
  a quarter.
- Edits take about 1.5 s from keystroke to diagram on the whole-model scope (91
  tables), including the 0.4 s wait.
- A table deleted by the editor that was named in the scope drops out of the diagram
  and the other scoped tables stay; the diagram empties, with a plain message, only
  when no scoped table is left. A table deleted outside the editor is reported as a
  problem, and the last diagram stays.
- The duplicate column name check is exact-case only.
- Comments in a model file that the editor rewrites are lost.
- In the problem banner, YAML parser messages are shown as the parser words them.
- If the base cannot be read (no `origin/main` or `main`, or a damaged repository), the
  editor marks changes against the working files at start and says so in a note.
- Concurrent edits by the assistant and the editor on the same file are noticed, but
  not locked against each other.
- The browser console was checked only weakly (tracking began mid-session).
- Windows was the only system run by hand.

## Known limits

- Rebuilding the diagram on each edit grows with the loaded scope; large scopes feel slower.
- The form edits only the fields it shows. Everything else needs "Show YAML" or the file.
- A rewritten file loses its comments; the file is written in the standard YAML style.
- If the server is restarted while a page is open, the page returns to the start screen
  and the scope has to be chosen again.
- "Change scope" is filled in only with a scope loaded from the start screen on this
  page; after a page reload it starts empty.
- A new table outside the pattern of the current scope does not show in the list until
  the scope includes it.
- The new-relationship target list shows every table of the model in one list.
