# User guide: project team members

How to propose a change to a data model, with the modeling assistant or without it.
The data architect (DA) guide is `docs/user-guide-da.md`.

**What you do, in one line:** you draft a change, send it as a pull request, read the
feedback from the automated checks, and a data architect decides. You never approve or
merge your own change.

**Status of this guide.** Written from the code, skills and workflows. The assistant path
follows the skills in `authoring/skills/`. Commands marked "not tried" were not run
while writing it.

## What you need

| | With the assistant | Without |
|---|---|---|
| git | yes | yes |
| Python 3.12 | yes | yes |
| GitHub CLI (`gh auth login`) | yes | optional: the GitHub web page can do the same |
| Claude Code | yes | no |
| Atlassian MCP server, only to retrieve requirements from Jira and Confluence | once, see `docs/requirements-from-jira.md` | no |
| A clone of the models repository, `data-models-catalog` | yes | yes |

Once per clone, and again whenever `app.pin` changes (the assistant tells you when):

    scripts\bootstrap.ps1        # Windows
    scripts/bootstrap.sh         # macOS and Linux

It checks out the app under `.app/` at the commit `app.pin` names, creates `.venv` and
installs the app's requirements. Never edit anything under `.app/`. On macOS and Linux
the interpreter is `.venv/bin/python` instead of `.venv/Scripts/python`.

## Start from fresh data

To explore with a clean copy of the two AdventureWorks databases (as extracted, in the
current format), run in your clone of the models repository, with no uncommitted
changes:

    scripts/reload-demo.ps1

(`scripts/reload-demo.sh` on macOS and Linux.) It makes a local branch
`demo/reload-<date>` with `models/` restored from the newest `demo-baseline-*` tag.
Nothing is pushed. To go back to it later, run it again.

The script stops, and changes nothing, if you have uncommitted changes, files under
`models/` that are not committed, or no `demo-baseline-*` tag (run `git fetch --tags`).
Commit or stash your work first. To restore an older baseline: `--tag <name>`. Your
branches are not touched, so a change you drafted earlier is still on its own branch.

## How a change travels

1. You draft it on a branch named `model/<short-topic>`.
2. You open a **draft** pull request into `main`.
3. Checks run on it by themselves:
   - `model-schema`: the files are valid. Required.
   - `standards`: the modeling rules that a script can check. Required.
   - `ai-review`: an AI reviewer reads the change. It advises; it cannot approve. Required.
   - An impact report is posted as a comment: who is downstream of what you changed.
   - Labels are added: `origin:project` and one of `change:breaking`, `change:additive`,
     `change:other`.
4. When the AI review passes, the draft is marked ready and the DAs are asked to review.
   If it fails, the pull request stays a draft: read the comment, fix, push again. After
   three failed reviews it gets the label `needs-da-help` and a DA is asked to help.
5. A DA approves and merges, or asks for changes, or rejects with a reason. The official
   model is unchanged until the DA merges.

The rules are in `.app/standards/RULES.md` (generated from `rules.yaml`, which is the
only definition of a rule). Most are about names (PascalCase, `<Table>ID` keys),
descriptions on every object and column, primary keys, relationships with a
cardinality, personal data classified `pii`, and a written justification for breaking
changes that downstream things use.

## With the assistant

Run `claude` inside your clone and say what you need, in business words:

> We need to record which promotion code a customer used on an order.

It follows these skills; you do not have to name them.

| You say something like | Skill | What it does |
|---|---|---|
| "Start a session" | `start-session` | Syncs `main`, lists your open requests and their checks, offers to delete branches that were merged |
| A business need, or "add / rename / drop ..." | `model-change` | Finds the platform, asks what a row means, what identifies it, what it connects to, which columns hold personal data. Proposes the design as a table, **waits for your agreement**, then edits the YAML on a `model/` branch |
| "Show it on a diagram" | `erd-editor` | Opens the local diagram editor (see below) |
| "Retrieve the requirements for `<label or epic>`" | `retrieve-requirements` | Copies the PRD, its Jira epics and stories into `requirements/<project>/` (never committed), then reports what it found. Afterwards say "use the requirements in `requirements/<project>`" to model from them. Setup and limits: `docs/requirements-from-jira.md` |
| "Who is affected?" | `impact-preview` | Downstream tables, views and reports. For a drop, rename or narrowing it asks your reason and who has been told |
| "Review it like the AI will" | `model-review` | Predicts the AI review before you send |
| "Prepare this for review" | `open-model-pr` | Checks, commits only your model files, writes the description, asks for **explicit confirmation**, pushes, opens the draft pull request. Also reports status and comments on a request already sent |

Things the assistant does for you: Git, YAML, branch, push, pull request.

Things it will not do: approve or merge, push to `main`, edit anything outside `models/`,
switch GitHub accounts. It checks that you are signed in as yourself before it writes to
GitHub, and stops if the account looks wrong. If sending fails it keeps your local work
and tells you why.

Your answers matter: it will not invent business meaning. A description you cannot
support is worse than a question.

After sending, ask "what is the status of my request?". It reads the checks, the review
comments and any rollback, and explains the findings in plain words.

## Without the assistant

Everything the assistant does is ordinary git and GitHub plus a few local tools.

### 1. Branch

    git fetch origin
    git switch -c model/<short-topic> origin/main

### 2. Edit the model files

One YAML file per table or view: `models/<platform>/<Model>/<stem>.yaml`, for example
`models/sqlserver/AdventureWorks2019/Sales.SalesOrderHeader.yaml`. Copy the field order of
a neighbouring file. Platform notes:

    .venv/Scripts/python -m tools.platforms list
    .venv/Scripts/python -m tools.platforms guidance sqlserver

What a file may contain is `.app/platforms/<id>/schema.json`.

**Before a new table.** The assistant searches the model for tables that may already hold the same concept and tells you what it finds. The AI review does the same on the pull request: a new table that repeats a concept gets "Not recommended" unless the description has a line starting `Justification:` followed by the table's name and the reason. It compares tables within one model only.

Rules of thumb (the full text is `.app/authoring/skills/model-change/SKILL.md`):

- Ids are how a change is recognised. Object: `<platform>.<prefix>.<namespace>.<object>`;
  column: the object id plus `.<column>`; all snake_case. Example:
  `sqlserver.aw2019.sales.sales_order_header.promo_code`. Take platform and prefix from the
  model's `model.yaml`.
- **Rename:** change the names, keep the id. A new id reads as a drop plus an add.
- **Drop:** remove the column and every key, index and relationship that names it.
- Every object and column needs a `description`. Model files carry no classification: the
  data catalog does, and the review warns the data architect about personal data. Ask the
  assistant for a table and it also tells you each column's classification from the catalog.
- Subject areas are edited only in the model's `model.yaml`; a table id listed there must exist.
  A new table may be left out of every area, but the review then warns the data architect, and
  it always shows them the areas you proposed. Say which area you mean in the pull request.
- Editing a file changes no database.

### 3. Check it

    .venv/Scripts/python -m tools.preview

This runs what CI runs, except the AI review: validation, the rules a script can check,
the change classes and the impact report, on your working tree. It compares with
`origin/main`; `--base REF` changes that. Fix what it reports and run it again.

You cannot run the AI review without the assistant. It runs in CI and you read its
comment on the pull request.

### 4. Commit and send

    git add models/
    git commit -m "<what and why>"
    git push -u origin model/<short-topic>
    gh pr create --draft --base main --title "<title>" --body-file <file>

Or open the pull request on the GitHub page and tick "Create draft". Fill the template:

- **Summary:** what changes and why, in business terms.
- **Change classes:** `breaking`, `additive` or `other`, as `tools.preview` reports.
- For anything dropped, renamed, narrowed or tightened that something downstream uses, a
  line starting `Justification:` with your reason (rule I-01 needs it). Add `Closes #<n>`
  if it answers a request issue.

Check the description before you send:

    .venv/Scripts/python -m tools.preview --body <file>

Editing the description later reruns the checks.

### 5. Follow it

    gh pr view <number> --comments
    gh pr checks <number>

or the pull request page. Fix what the AI review or `standards` report, commit, push; the
checks rerun on the new commit. Do not click "Ready for review" yourself: the checks app
does it when the AI review passes.

## The ERD editor (both paths)

A diagram in the browser where you see tables and relationships and change them directly.
Optional. It edits your working tree live and never runs a git write.

    .venv/Scripts/python -m tools.erd_editor --model AdventureWorks2019

Get onto your `model/` branch first (step 1 above). When you are done, commit and send as
usual. All flags, the panels and what the marks mean: `docs/erd-editor.md`.

Columns show their data classification from the data catalog, for example
`[Confidential · Contact]`. `[?]` means the catalog does not list the column, for example a
column you just added; that is not the same as no personal data. You cannot change a
classification here: a data architect does.

To only look: `python -m tools.erd_html` writes a read-only interactive page
(`docs/erd-viewer.md`). Pull requests in the models repository can also get a diagram
preview.

## Working a proposal with a data architect

If a DA wants to go through your proposal together, they may set up a live session and
open it in the editor. Between sessions you can reopen it, add changes, and see theirs.
The assistant does the git for this (skill `co-design`). Read `docs/co-design.md`. Set your
own `git config user.email`: the marks that show the other person's changes depend on it.

## When something goes wrong

| What you see | What it means |
|---|---|
| `reload-demo` refuses | Uncommitted changes, untracked files under `models/`, or no baseline tag. Commit or stash, `git fetch --tags`, run it again |
| `model-schema` fails | A file is not valid for its platform or `model.yaml`. Read the check's summary; fix the file. Not mergeable until fixed |
| `standards` fails | A blocking rule is violated by your change. The comment names the rule id; see `RULES.md`. A rule that seems wrong for your case: say so in the pull request, the DA decides |
| `ai-review` fails | Findings with ids (F1, F2 ...). Fix and push. Three failures bring in a DA |
| The pull request stays a draft | The AI review has not passed for your latest commit |
| The assistant says "tools out of date" | `app.pin` moved. Run `scripts/bootstrap`, restart `claude` |
| Pull request is behind `main` or in conflict | `git fetch origin`, then `git rebase origin/main` or merge it, push again |
| You cannot approve your own request | By design: a DA decides |

## Rules for everyone

- Only your own GitHub account. Do not borrow another person's credentials.
- Change only `models/` files. Not `.app/`, `.github/` or `app.pin`: those need a DA, and
  `app.pin` decides what the checks enforce.
- If a rule or a tool seems wrong, say so in the pull request, or open an issue in the app
  repository.
