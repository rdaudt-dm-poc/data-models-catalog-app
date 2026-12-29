---
name: erd-editor
description: Use when someone asks to open, show or edit the data models in the ERD editor, or on a diagram they can look at and change, instead of describing the change in words.
---

# Opening the ERD editor

The ERD editor is a diagram in the browser where the person sees tables and
relationships and edits them directly. It is optional: they can always keep
working only with you. For a pull request that already exists, use `co-design`
instead. Use plain words: say "diagram" and "your change", not
"branch" or "YAML".

## 1. Get onto a branch for this change

The editor writes the person's files as they edit, on whatever branch is checked
out, so the branch comes first. Check the current branch with `git status`.

- Already on a `model/` branch for this request: stay on it.
- On `main`, or on any other branch that is not a `model/` branch for this
  request: run `git fetch origin`, then
  `git switch -c model/<short-topic> origin/main`, exactly as `model-change` does,
  before the editor starts. If that branch name already exists, pick another name,
  or switch to it if it is this person's earlier work on the same request.
- If there are uncommitted changes you did not make, ask before switching.

## 2. Pick the scope

Choose it from what the person said, and say what you chose:

| The person said | Flags |
|---|---|
| A whole model | `--model <Model>` |
| Table names or a name pattern | `--model <Model> --table <pattern>` (repeat for more) |
| A subject area of a model | `--model <Model> --area <area>` (the areas are listed in the model's description file) |
| Nothing specific | no scope flags: the page shows a start screen to choose from |

`--table`, `--area`, `--depth` and `--allow-large` only work together with
`--model`; without it the editor exits with an error.

The editor shows the direct neighbours of the chosen tables too (`--depth` is 1
by default). `--depth 0` shows only the chosen tables; the most is 3.

Explain the limits in plain words. Above 150 tables the editor wants a yes from
the person first. On the start screen that is the "Load anyway" button. When you
chose the scope yourself, it exits with an error unless started with
`--allow-large`: ask the person, and only if they agree run it again with
`--allow-large`. Above 1,500 tables it refuses, and a narrower scope is needed.

## 3. Start it

Run `python -m tools.erd_editor` with the repository's virtual environment
interpreter (`.venv/Scripts/python` on Windows, `.venv/bin/python` on macOS and
Linux), with the flags from step 2 and without `--no-browser`, so it opens the
browser itself. Add `--no-browser` only if the person asks for it.

Start it as a background process, with stdout and stderr redirected to two files
outside the repository (in the session's temporary folder; files inside the
working tree would show up as changes and could end up in the pull request).
Capture the process id when you start it:

- PowerShell: `Start-Process -PassThru -RedirectStandardOutput <out file> -RedirectStandardError <err file> .venv/Scripts/python -ArgumentList '-m','tools.erd_editor',...`, then read `.Id`.
- bash: run it with `> <out file> 2> <err file> &`, then read `$!`.

Read the stdout file until the single line `ERD editor: http://127.0.0.1:<port>/`
appears, for up to about 30 seconds. Then tell the person, in plain words: "The
editor is ready. Open this link if it did not open by itself: <url>".

If the line does not appear in that time, or the process has exited, read the
stderr file and explain the problem in plain words: the scope matched nothing or
names something that does not exist, a flag was used without `--model`, the
models folder is missing, or (only if you asked for a port) the port is busy.
Offer a narrower or different scope. Do not retry in a loop.

Say this once, when you hand over the link:

- Edits are saved to the files as they go, and so are the positions of moved tables.
- Nothing is sent to the data architects until they ask you to.
- You can still change the same files yourself, and the editor picks it up.
- Columns show their data classification from the catalog, for example `[Confidential · Contact]`.
  `[?]` means the catalog does not list the column (new or renamed), which is not the same as
  no personal data. It is read-only here: a data architect changes a classification.
- They can close the editor tab at any time.

## 4. While they work

The person edits the files in the editor and you cannot see it happen, so what you
know of the model goes out of date. Before you answer any question about tables,
columns or relationships while the editor is open or after it was open, read the
files again with `python -m tools.model_show <table>`. Never answer from what you
wrote or read earlier.

Catch up whenever the person says they changed something, and also before you edit
files, run `python -m tools.preview` or open a pull request: run
`python -m tools.model_show` (it ends with the model files that differ from the
last commit) and `git diff -- models/`, then say in plain words what they changed,
for example "You added the column Notes to Widget". Never overwrite their edit.

If they ask you to change something, edit the files as `model-change` describes;
the editor shows the result.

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

When the person is done, or asks, stop the editor you started. Use the process id
you captured, not the background task id of your tool. On Windows the virtual
environment's interpreter starts the real one as a child, so first check that the
process id is still the one you started, then run `taskkill /PID <pid> /T /F`
(without `/F` Windows answers that the process "can only be terminated forcefully"
and the editor keeps running). On macOS and Linux run `kill <pid>`.

After it has stopped, catch up as in step 4 before the next answer: the person may
have made edits you have not seen. The editor closing sends you no signal.

Never stop a process by name (`/IM python.exe`, `pkill python` or similar).
Never stop a process you did not start.
