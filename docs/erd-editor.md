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
| `--port N` | Port, 0 to 65535. Default 0: any free port |
| `--no-browser` | Do not open the browser |

With `--model` and no `--table` or `--area`, the whole model is loaded.

Exit codes: 0 after Ctrl+C. 2 for a scope problem, a missing `models` folder, no models,
a port out of range or in use, or a bad flag combination; the reason is on stderr,
prefixed `erd_editor:` (a bad flag gets the usage text).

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
"Change scope" later returns to this choice (it opens with the pattern box empty and
the depth at 1, not with the current scope filled in).

## What the panel does

The page has the diagram (the same viewer as `docs/erd-viewer.md`) and a panel on the
right, about a quarter of the width and at least 20 rem.

- A list of the loaded tables, with a mark for each: `+` added, `~` changed or
  renamed, `-` removed, and a warning sign for a breaking change. Marks are against
  the base, so they show what you changed since the branch left `main`. The same marks
  are on the diagram. Tables outside the loaded scope are in a collapsed read-only
  group, and edges to them are drawn dashed.
- Click a table to open its form: table fields (description, owner, logical name, schema,
  name), its columns (name, type, nullable, description, logical name, classification,
  primary key), and its relationships (target, column pairs, cardinality, identifying).
  Add and delete columns and relationships; delete asks a second time.
- "Add table" creates a table file in the chosen model, with at least one column and a
  primary key, and lists it in the model's subject areas.
- "Show YAML" shows the whole file of the open table for anything the form does not
  cover. It is saved the same way as the form, and the same checks apply.
- Deleting something that is still referenced (a table that another table has a
  relationship or dependency to) is refused; remove the reference first.
- The hand-off box (see below).

An edit that would make the model fail its structure checks is refused with a message
and not written.

## What is saved when

- Form edits save on their own about 0.4 s after you stop typing. There is no Save
  button and no "Saved" label; the diagram changing is the sign.
- An edit that makes the model invalid is not written. The message is shown beside the
  field, the value you typed stays, and the diagram keeps the last valid state.
- If a file on disk becomes invalid (for example you or the assistant break the YAML in
  another program), the page shows a "Problem" banner and keeps drawing the last valid
  diagram. Fixing the file clears the banner. The parser's own wording is shown as it
  is.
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

## Hand off to the assistant

The panel lists the files you changed (against the base) and shows this text, with a
Copy button:

    Open a draft pull request for my model changes in the working tree, using the models workflow.

Paste it to the assistant. It runs the preview and the impact check, agrees the design
with you and asks for your confirmation before it publishes anything (skills
`model-change`, `impact-preview`, `open-model-pr`).

## Security

- It listens on 127.0.0.1 only.
- Every request must carry a `Host` of `127.0.0.1:<port>` or `localhost:<port>` (against
  DNS rebinding) and, if it has an `Origin`, the page's own. A cross-site request is
  refused with 403, with one exception: a top-level navigation to the page itself, so a
  link to the editor works. Writes must be `application/json`, at most 1 MiB.
- Names and descriptions from the files are drawn as text, never as markup.

## What was tested and what was not

Automated, in `tests/` (`test_erd_edit.py`, `test_erd_session.py`, `test_erd_server.py`,
`test_erd_editor_cli.py`, `test_erd_editor_js.py` and the others named `test_erd_*`):
every edit operation, session behaviour (base, layout file, polling, conflicts, invalid
files), server routes and the Host/Origin rules, the command line, and the pure helpers
of the page under node. A missing `node` skips the node tests locally and fails them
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

Not verified, or open:

- The narrow-window layout was never seen in a real browser (the tool could not resize
  the window); it was read from the CSS only. Below about 1280 px the panel is wider than
  a quarter.
- Edits take about 1.5 s from keystroke to diagram on the whole-model scope (91
  tables), including the 0.4 s wait.
- Tables deleted by the editor in this session that were named in the scope are handled
  (the diagram empties with a message), but a table created and deleted outside the
  session is not covered.
- The duplicate column name check is exact-case only.
- Comments in a model file that the editor rewrites are lost.
- YAML parser messages are shown as the parser words them.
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
- If the server is restarted while a page is open, the page reconnects but keeps the
  old scope and does not go back to the start screen.
- "Change scope" does not pre-fill the current scope.
- A new table outside the pattern of the current scope does not show in the list until
  the scope includes it.
- After a reload the Show filter can be "With neighbours", which hides tables not near a
  change; switch to "All loaded".
- The new-relationship target list shows every table of the model in one list.
