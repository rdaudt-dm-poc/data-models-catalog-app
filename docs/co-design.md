# Co-design of a model proposal in the ERD editor

A proposal sometimes needs several rounds between a data architect (DA) and a project
member, and a thread of GitHub comments is a slow way to do it. This is how to settle it
in a live meeting, and carry on between meetings, while git and GitHub stay the record.
There is no real-time sync: the screen share is the live part, and the shared state is
the pull request branch. Design: `docs/superpowers/specs/2026-12-18-erd-co-design-design.md`.

## The workflow

1. A project member opens a proposal (a pull request on a `model/<topic>` branch), as
   today. A DA may start one too; after that it makes no difference who did.
2. The DA starts the review, finds many questions, and decides a live session is faster
   than comments. A meeting is set.
3. At meeting time the DA asks the assistant to open the pull request in the ERD editor
   (skill `co-design`), shares the screen (Zoom, Teams, anything), and the group goes
   through the proposal with the DA driving the editor. The DA keeps, rejects or adds
   elements by changing the diagram live.
4. At the end the DA asks the assistant to save the session (the panel has a box with the
   line to paste). The modified proposal goes to the pull request branch, with one pull
   request comment that says what was kept, rejected and added. Another meeting is set.
5. Between meetings either person (the DA, or the one who made the proposal) opens the
   pull request again with the same skill. The diagram shows `◆` marks on what the other
   person changed since their own last commit. They edit and save the same way.
6. At the last meeting they go over the current state and reach a conclusion. The DA
   then decides through the normal decision flow. Nothing about who approves or merges
   changes. A DA who pushed the last save cannot approve the pull request (the
   `review-gate` ruleset requires approval by someone other than the last pusher): another
   DA approves, the project member pushes a later change and the DA then approves, or the
   DA merges through the bypass with a `/decision`.

## Commands

- In the models repository, ask the assistant to open a pull request in the editor; it
  uses the skill `co-design` (open flow: identity, clean working tree or your agreement
  to switch, check out the PR branch, read the PR comments, start the editor).
- The editor itself: `python -m tools.erd_editor --model <Model> [--since REF]`
  (`docs/erd-editor.md` has every flag).
- To save: paste the line from the panel's "Save this session" box, or say it yourself:
  `Save this session to the pull request branch, using the models workflow.`

## What the diamond means

A `◆` (with a dotted underline on names, so colour is not the only sign) marks a table,
column or relationship that differs from **your own last commit on the branch**: what
others pushed since, and your own edits in this session that you have not saved yet. The
panel has a section `Since your last save` listing them. It is separate from the marks
against `main` (`+ ~ -` and a warning sign), which stay as they are.

How "since" is found (`tools/erd_since.py`): the newest commit after the fork point from
`origin/main` (else `main`) whose author is `git config user.email`. What other people
did after that commit is what you see, together with your own unsaved edits.
`--since REF` replaces it with any commit or ref.

Limits:

- It is your own newest commit on the branch after the fork point. If git has no
  `user.email`, or you have no commit of your own on the branch, there are no marks and a
  note says why. If the branch has no commits after the fork point (for example you are
  on `main`), there are no marks and no note.
- The comparison is with the working files, so your own unsaved edits get a `◆` too, until
  you save. A `◆` does not by itself mean someone else made the change.
- A table, column or relationship removed since then is drawn as a ghost marked as
  removed since, so a rejection stays visible. Relationships (edges) removed since are
  not drawn as ghosts.
- An unknown `--since` ref stops the editor with exit code 2.
- The marks come from commits, never from anything the editor remembers.
- Each person needs their own `user.email` (set it per clone). Commits made in the GitHub
  web UI use a noreply email and are not counted as yours.
- In a shallow clone, or with no `origin/main` or `main`, there are no marks and no note.
- Marks refresh only after the editor is restarted; after a save the assistant offers to
  restart it.
- The Save box lists the files that differ since the other save, not exactly what will be
  committed.

## What saving does, and why it is safe

The editor never runs a git write; the assistant does, through the skill, under the
identity rules of `open-model-pr`.

1. It commits the `models/` files of the session locally, with a `Co-design: <date>`
   trailer as a record on the commit.
2. It fetches the branch and rebases your commit onto it.
3. It shows you the summary and waits for your explicit confirmation.
4. It pushes to the pull request branch and posts one comment with Kept / Rejected /
   Added and the reasons.

Each save push reruns the checks and the AI review, and failures count toward the three
failed reviews that add the `needs-da-help` label. If there is nothing to commit under
`models/`, the assistant says so and stops.

Safety: nothing is published before the confirmation. There is no force push, ever. If
the rebase has a conflict, it is aborted and your work is kept. The assistant never
marks the pull request ready, approves or merges.

## Not built

- The guarded save button in the editor (stage 3 of the design). Built only if pasting
  the line proves clumsy.
- A personal "last seen" marker kept in the git folder.
- Worktree support: opening needs a clean working tree or your agreement to switch.
- "Revert this element to `main`": delete or edit by hand.
- Per-edge ghosts for relationships removed since.

## Not verified

What was run (2026-12-18, Windows only):

- The automated suite (`CI=1 .venv/Scripts/python -m pytest -q`, so a missing node fails).
  Result: 885 passed in 369 s (baseline before this work: 849).
- A scratch end-to-end check outside the repository: the sample models in a new git repo,
  a commit on `main`, a branch `model/x`, one commit authored `me@example.com`, then a
  commit authored `other@example.com` that added a column to `dbo.AWBuildVersion`. The
  editor was started on that repo with `--model AdventureWorks2019 --no-browser --port 0`
  and `/api/diagram` fetched with curl. Seen: `since_files` listed the changed file;
  `models[0].since` was `{nodes: [that table], count: 2}`; the table had `since:
  "changed"` and the new column `since: "added"`; no notes. The server was then stopped.

Not verified:

- **The page was not opened in a browser.** The `◆` marks, the dotted underline, the
  panel section `Since your last save`, the two hand-off boxes and the `Save session`
  button were exercised only by the node tests on a small DOM stub. How they look is
  unseen.
- The skill `co-design` was tested as text (`tests/test_skills.py`). No assistant ran the
  open or save flow against a real GitHub pull request: the commit, rebase, push and
  comment steps were never executed end to end.
- Only Windows. Not macOS or Linux.
- `since` was checked with two authors in one scratch repo, not with a real second
  clone, a rebased branch, or a branch whose fork point moved.
- Larger models (marks and ghosts on the whole 91-table scope) were not timed.

Parked improvements (co-design):

- Stage 3 of the design, the guarded save button, if pasting the line proves clumsy.
- `erd_since`: guard an explicit ref that starts with `-` (`--end-of-options`).
- `merge_since` shares the `notes` list with its input.
- No edge-marker viewer test.
- The SINCE whitelist is duplicated in `erd.js` and `editor.js`.
- No test for `since_files` undefined, or for a list refresh while the save box is open.
