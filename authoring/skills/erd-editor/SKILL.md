---
name: erd-editor
description: Use when someone asks to open, show or edit the data models in the ERD editor, or on a diagram they can look at and change, instead of describing the change in words.
---

# Opening the ERD editor

The ERD editor is a diagram in the browser where the person sees tables and
relationships and edits them directly. It is optional: they can always keep
working only with you. Use plain words: say "diagram" and "your change", not
"branch" or "YAML".

## 1. Get onto a branch for this change

The editor writes the person's files as they edit, on whatever branch is checked
out, so the branch comes first. Check the current branch with `git status`.

- Already on a `model/` branch for this request: stay on it.
- On `main`, or on any other branch that is not a `model/` branch for this
  request: run `git fetch origin`, then
  `git switch -c model/<short-topic> origin/main`, exactly as `model-change` does,
  before the editor starts.
- If there are uncommitted changes you did not make, ask before switching.

## 2. Pick the scope

Choose it from what the person said, and say what you chose:

| The person said | Flags |
|---|---|
| A whole model | `--model <Model>` |
| Table names or a name pattern | `--model <Model> --table <pattern>` (repeat for more) |
| A subject area of a model | `--model <Model> --area <area>` (areas are listed in its `model.yaml`) |
| Wants to see neighbours too | add `--depth <n>` |
| Nothing specific | no scope flags: the page shows a start screen to choose from |

Explain the limits in plain words: above 150 tables the editor asks for
confirmation first (`--allow-large`, or the "Load anyway" button on the page);
above 1,500 it refuses, and a narrower scope is needed.

## 3. Start it

Run `python -m tools.erd_editor` with the repository's virtual environment
interpreter (see `CLAUDE.md`), as a background process, with the flags from step 2
and without `--no-browser`, so it opens the browser itself. Add `--no-browser`
only if the person asks for it.

Read its output for the single line `ERD editor: http://127.0.0.1:<port>/`. Then
tell the person, in plain words: "The editor is ready. Open this link if it did
not open by itself: <url>". Note the process id of what you started.

If the line does not appear within about 30 seconds, or the process exits, read
its error output and explain the problem in plain words: the scope matched
nothing or names something that does not exist, the models folder is missing, or
the port is busy. Offer a narrower or different scope. Do not retry in a loop.

Say this once, when you hand over the link:

- Edits are saved to the files as they go.
- Nothing is sent to the data architects until they ask you to.
- You can still change the same files yourself, and the editor picks it up.
- They can close the editor tab at any time.

## 4. While they work

Answer questions about the model as usual. If they ask you to change something,
edit the files as `model-change` describes; the editor shows the result.

## 5. Send the change

When the person asks to propose or send the change, the files in the working tree
are the draft. The editor shows the request "Open a draft pull request for my
model changes in the working tree, using the models workflow." and it counts as
such a request. Continue with the existing flow:

1. Run `python -m tools.preview` (step 4 of `model-change`) and explain the
   findings in plain words.
2. If anything is dropped, renamed, narrowed or tightened, continue with
   `impact-preview`.
3. Then `open-model-pr`. Its rules are unchanged: agree the design with the person
   first and get their explicit confirmation before publishing. Never say the
   change was sent until the remote request exists.

## 6. Stop it

When the person is done, or asks, stop the editor process you started, by its
process id. Never stop a process you did not start.
