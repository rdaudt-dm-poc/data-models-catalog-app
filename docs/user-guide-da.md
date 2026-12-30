# User guide: data architects

How a data architect (DA) reviews and decides on model changes, with the modeling
assistant or without it. The project team guide is `docs/user-guide-team.md`.

**What you do, in one line:** the checks and the AI review advise; you decide. You read the
pull request, approve or reject it, merge it, and, when you go against a finding or a
check, record why.

**Status of this guide.** Written from the code, skills and workflows. Commands marked
"not tried" were not run while writing it.

## What you need

- git, Python 3.12, the GitHub CLI (`gh auth login`) and Claude Code (assistant path only).
- A clone of the models repository, `data-models-catalog`, and `scripts/bootstrap`
  (`.ps1` or `.sh`) run once, and again whenever `app.pin` changes.
- To be listed as `da` in `config/project.yaml` (in the models repository) and be a member of
  the `data-architects` team. Both the assistant skills and the CI checks use this to know
  who may decide.
- Your own git email set (`git config user.email`), if you will co-design.

## What reaches you

A project member's pull request goes through these steps by itself:

| Step | What you see |
|---|---|
| Checks | `model-schema`, `standards` and `ai-review` (all three required), plus an impact report comment |
| Labels | `origin:project` or `origin:da`; `change:breaking`, `change:additive` or `change:other` |
| Ready | When the AI review passes the draft turns ready, and you are asked to review. The label `ai-recommends-approval` is set |
| Needs help | After three failed AI reviews: label `needs-da-help`, you are asked to review |

The branch rules (`review-gate` and `model-integrity`): one approving review, from a code
owner (`CODEOWNERS` is the `data-architects` team), on the latest push, with `standards`
and `ai-review` passing and the branch up to date; no pushes straight to `main`.
`model-schema` has no bypass. The `data-architects` team can bypass through a pull request.

The AI review advises only. It can be wrong; "unknown" in the impact report is not "safe",
because lineage is partial and view use is judged by column name.

The AI review comment always has a **Subject areas** section. It warns about new tables that
are in no area (allowed, but yours to decide), shows the areas the author proposed for new
tables, flags new areas, and lists changes to existing assignments. To change an assignment,
ask the author to edit `model.yaml` on the pull request, or merge and fix it in a later pull
request.

## With the assistant

Run `claude` in your clone and say what you need.

| You say | Skill | What it does |
|---|---|---|
| "Start a session" | `start-session` | Syncs `main`, shows open requests with checks and review state, and the ones waiting on you |
| "Catch me up" / "what happened this week" | `recent-activity` | Reads GitHub only. Waiting on you first, then a log by request for the window you name (since your last look, last 24 hours, since Monday ...). Remembers your last look |
| "Retrieve the requirements for `<label or epic>`" | `retrieve-requirements` | Copies the PRD, its Jira epics and stories into `requirements/<project>/` (never committed). Setup, which installs the Atlassian MCP server once: `docs/requirements-from-jira.md` |
| "Who is affected by #12?" | `impact-preview` | Downstream tables, views and reports |
| "Review #12 the way the AI does" | `model-review` | A second reading against the rules |
| "Record my decision on #12" | `da-decision` | Summarizes the change, asks which decision and for each finding a disposition, drafts the comment, posts it after you confirm |
| "Open #12 in the editor" | `co-design` | Live session on a proposal (see below) |

`da-decision` checks first that your GitHub login is `da` in `config/project.yaml`, reads the pull
request and its checks, and that the AI review is for the latest commit. It never chooses
a disposition or a reason for you, and it never merges: you do that.

The assistant does not approve or merge, push to `main`, or edit outside `models/` unless
you asked it to in this session.

## Without the assistant

Everything is the GitHub page, plus `gh` and a few local tools.

### Review

1. Open the pull request. Check the author and the labels.
2. Wait for `model-schema`, `standards` and `ai-review`.
3. Read the impact report and the AI review comment. The review lists findings with ids
   (F1 ...), each tied to a rule; the rules are in `.app/standards/RULES.md`.
4. For anything you want to see locally:

        gh pr checkout <number>
        .venv/Scripts/python -m tools.preview

   The diagram of the change: `python -m tools.erd_editor --model <name>` on that branch,
   or the pull request's diagram preview. Both show each column's data classification from
   the catalog (`[Restricted · GovernmentID]`); `[?]` is a column the catalog does not list.
   The preview reads the catalog from `main`. You change a classification in
   `catalog/overrides.yaml`, never on the diagram.

### Approve and merge

1. **Files changed**, then **Submit review**, select the **Approve** radio button, and
   submit again. Typing "Approve" in the text box is not enough: it records a comment and
   the merge stays blocked.
2. On the **Conversation** tab, **Merge pull request**, then confirm.
3. If the button is grey: wait for the three checks, or check you are signed in as a
   `data-architects` member. The author cannot approve their own pull request, and with
   last-push approval a DA cannot approve a branch they pushed to.

### Reject, or merge against a finding

Comment on the pull request with the verb alone on the first line:

    /decision reject
    F1: reject - N-03 exempts legacy AdventureWorks names
    F2: defer - #41
    missed: K-02 models/sqlserver/AdventureWorks2019/Sales.SalesOrderHeader.yaml:12 - <what the AI missed>
    misread: F2 - <what>
    reason: Only DA available this week.

Decisions: `approve` (nothing to explain), `reject` (must not merge as it is),
`approve-with-exceptions` (merging against a finding or a failed check), `self-merge`
(merging your own change with no other DA). For a bypass merge each finding needs a
disposition: `accept` (fixed or will be fixed here), `reject` (the finding is wrong, needs
a reason) or `defer` (valid, tracked in an issue, needs its number). A rejection also needs
a **Request changes** review that cites the rule. The `missed:` line needs a real rule id,
file and line.

Wait for the checks app to answer **Recorded**. "Not recorded" says why. A decision written
against an older AI review is refused: wait until the review has run on the latest commit.
A decision cannot be added to a closed pull request.

Every merged or closed pull request adds a line to `decisions.jsonl` on the `decision-log`
branch. A bypass merge nobody explained opens an issue; answer it with a comment that gives
the reason.

### What happened lately

No script for the human version: the **Pull requests** list filtered by `is:open review:required`
shows what waits on you. With the tool:

    .venv/Scripts/python -m tools.activity --last-look
    .venv/Scripts/python -m tools.activity --since 2026-12-14T09:00:00-03:00

It prints JSON (not tried by hand). A time needs an offset.

### How well does the AI review do

    git fetch origin
    .venv/Scripts/python -m tools.metrics

Counts from the decision log by origin of the change, including where you recorded `missed:`
and `misread:`.

## Co-design: a live session on a proposal

When a proposal has many questions, a live meeting beats a comment thread. You open the
pull request in the ERD editor, share your screen, and drive: keep, reject or add elements
by changing the diagram. At the end you save the session to the pull request branch, with a
comment of what was kept, rejected and added, and set the next meeting. Either of you can
reopen it between meetings, and `◆` marks show what the other changed. At the last meeting
you decide through the normal decision flow.

- With the assistant: "open pull request <n> in the editor" (skill `co-design`), and
  "Save this session to the pull request branch, using the models workflow."
- Without it: `gh pr checkout <n>`, then `python -m tools.erd_editor --model <name>`; to
  save, commit only `models/`, `git fetch`, `git rebase origin/<branch>`, push (never force),
  and add the pull request comment yourself.

Each person needs their own `git config user.email`. Details and limits: `docs/co-design.md`.

## Reset the demo data

The shared repository's `models/` can be put back to the AdventureWorks baseline (the
extracted models, tag `demo-baseline-<date>`; newest wins):

1. Clean working tree in your clone, then `git fetch --tags origin`.
2. `scripts/reload-demo.ps1 --pr` (`.sh` elsewhere). It pushes `demo/reload-<date>` and
   opens a pull request that restores `models/`.
3. Comment `/decision self-merge` with a `reason:` line (and a disposition per finding, if
   the reply asks), wait for "Recorded", and merge through the bypass.

For a private copy, use `--local` instead: a local branch, nothing pushed. The seeded
scenarios (`seed/` branches) and the reset after a demo run are in `docs/demo-script.md`.
Refreshing the baseline from SQL Server: `docs/releasing.md`, "Lineage and extraction".

## Things only a DA changes

- **The app pin** (`app.pin`): which version of the checks and rules the models repository
  runs. A pin pull request has the `pin-review` comment listing what the move changes (rules,
  checks, who decides). Approve only after reading it. After the merge everyone runs
  `scripts/bootstrap` again. Release steps: `docs/releasing.md`.
- **The demo baseline:** the AdventureWorks models as extracted, tagged
  `demo-baseline-<date>` in the models repository. `scripts/reload-demo --pr` resets the
  shared demo to it through a pull request (decide it with `/decision self-merge`);
  `--local` gives you a private copy. Refreshing the baseline from SQL Server (Windows
  only): `docs/releasing.md`, "Lineage and extraction".
- **Who is a DA:** `config/project.yaml` in the models repository (read from `main`).
- **Setting up another organization:** [`adopting.md`](adopting.md).
- **Rules and exceptions:** `standards/rules.yaml` and `standards/exceptions.yaml` in the app
  repository. A change there changes what is enforced: the app pull request must say so.
- **A new platform:** `docs/adding-a-platform.md`.

## When something goes wrong

| What you see | What to do |
|---|---|
| `model-schema` red | No bypass: the author must fix it. Or, for a layout or id migration, see `docs/releasing.md` |
| `standards` or `ai-review` red and you want to merge | Bypass through the pull request, with a `/decision approve-with-exceptions` and a disposition for each finding |
| AI review "too large" or "did not run" | Review by hand; do not rely on it |
| `ai-review` for an old commit | Wait for the run on the latest commit before deciding |
| Telegram alerts | A demo-only extra: `docs/demo-notifications.md`. Not part of the normal workflow |
| The assistant says the tools are out of date | `app.pin` moved: run `scripts/bootstrap`, restart `claude` |
