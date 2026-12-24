# Co-design of a model proposal in the ERD editor

Status: approved and built (stages 1-2), 2026-12-18. Stage 3 is open. Corrected after
building: "since" is the author-based rule below, not a trailer.

## Intent

A model change proposal sometimes needs several rounds between a data architect (DA)
and a project team member, and a thread of GitHub comments is a slow way to do it.
A short live meeting, with the DA driving the ERD editor on a shared screen, settles
more in less time. The proposal then carries on between meetings: either person can
open it, change it, and the other sees what changed. It ends as it does today: the
DA approves a pull request.

This adds no real-time sync. The screen share is the live part. The shared state is
the pull request branch in git, so GitHub keeps tracking and governing everything.
What is missing today is the handover: opening a proposal in the editor, seeing what
changed since the last time, and saving the result back to the branch.

## Workflow (the user's, as understood)

1. A project member opens a proposal (a PR on a `model/<topic>` branch), as today.
   A DA may also start one; after that it makes no difference who started it.
2. The DA starts the review, has many questions, and calls a meeting.
3. In the meeting the DA opens the proposal in the editor, shares the screen, and the
   group goes through it. The DA changes the diagram live: keeps, rejects or adds.
4. At the end the modified proposal is saved to the PR branch. Another meeting is set.
5. Between meetings either person opens the proposal, sees what changed since the last
   session, adds changes, saves.
6. At the last meeting they review the current state and conclude. The DA approves the
   PR through the normal decision flow.

## Goals

- One command-level path to open any open PR's proposal in the editor, for the DA and
  for the project member alike.
- The diagram shows, besides the existing marks against `main`, what changed **since
  the last saved session**, so a returning person sees what the other did.
- One confirmed step saves the session to the PR branch, with a decision note in the
  PR (what was kept, rejected, added, and why).
- Everything the editor does today stays as it is, including that it runs only on
  the user's own computer and never runs a git write.

## Non-goals

- No live multi-cursor editing, no shared server, no sync between editors.
- No change to who approves or merges, to the checks, or to the AI review.
- No push from the editor itself (stage 3, only if needed; see Approaches).
- No in-editor chat, voice or video.
- Forks are not supported (same rule as `review.yml` and the PR viewer).

## Anti-goals

- A save that overwrites someone else's work: no force push, ever; a moved branch is
  fetched and combined, or the save stops and says why.
- A session that quietly publishes. Saving needs the person's explicit confirmation,
  as `open-model-pr` does, and the identity check stays.
- Marks that disagree with git: both comparisons come from commits, never from
  anything the editor remembers privately.

## Constraints

- The editor never runs git write commands (`docs/erd-editor.md`). Checkout, commit
  and push are done by the assistant, through skills, under the identity rules of
  `open-model-pr`.
- The editor writes live to the working tree. Opening a proposal therefore needs a
  clean tree or a branch switch the person agrees to (as the `erd-editor` skill does).
- Rewriting a file loses its YAML comments. Decisions go in the PR, not the files.
- Skills and tool changes reach the models repository only when `app.pin` moves, with
  a DA's approval (`docs/releasing.md`).
- The PR branch is in the same repository. Project members can already push `model/`
  branches there; a DA pushing to a member's branch relies on the repository's
  permissions and on `config/people.yaml` for the role check.

## Approaches considered

For how the session is saved:

- **A. Through the assistant (chosen, stage 2).** The editor shows what changed and a
  hand-off line. The assistant checks identity and the model, shows the summary,
  gets confirmation, commits, pushes and posts the note. Keeps the editor's promise.
  Costs one pasted line in the meeting.
- **B. A button in the editor (stage 3, only if A proves clumsy).** The editor commits
  and pushes to that one branch. Breaks the "no git writes" promise, needs a session
  token, and strict limits (only the PR branch, only `models/`, no force push).
- **C. A shared server holding the proposal.** Real-time, but a second source of truth
  beside git and new infrastructure. Rejected for this workflow.

For where the "since" comparison comes from:

- **Own newest commit (chosen).** "Since" is the newest commit after the fork point from
  `origin/main` (else `main`) authored by `git config user.email`: what others did since
  I last saved. A trailer-based rule (newest commit with a `Co-design:` trailer) was
  considered first and dropped: it shows nothing to the person who opens the proposal
  after the other person saved. The trailer is still written on saved sessions, as a
  record. Everything comes from commits and survives clones.
- **Per-person "last seen" kept in the git folder** (like the layout file). Personal,
  not shared; useful between meetings but confusing in a meeting. Possible later as
  a second marker.

## Design

### 1. Open a proposal (stage 1)

- A new skill `co-design` (in `authoring/skills/`, listed in `authoring/CLAUDE.md`).
  The person gives a PR number or describes the proposal; the skill finds the PR with
  `gh`, checks identity, requires a clean working tree (or asks), fetches and switches
  to the PR branch (`gh pr checkout`), reads the PR's comments for context, and
  starts the editor on the PR's model through the existing `erd-editor` steps.
- The editor gets one new flag, `--since REF`. Without it, the default is the newest
  commit after the fork point authored by `git config user.email`; with no `user.email`
  or no commit of your own, there are no since-marks and a note says why. An unknown
  ref exits 2. `--base` is unchanged (against `main`).
- The session reads both bases once at start, like `--base` today. `erd_data` computes
  the since-marks the same way as the base marks (tables, columns, relationships).

### 2. What the person sees

- The existing marks (`+ ~ - ⚠` against `main`) stay. A second, visibly different
  mark says "changed since your last save" on the boxes and in the table list.
- A panel section "Since your last save" lists those changes, so the meeting can start
  from "here is what moved since we last met".
- Rejecting something the proposal adds is done with the delete controls that exist.
  A changed value is edited back by hand; the form shows the `main` value next to it
  (in stage 1 only if it is cheap; otherwise a stage 2 item).

### 3. Save the session (stage 2)

- The panel shows a second hand-off box beside the existing one: "Save this session to
  the pull request branch, using the models workflow."
- The `co-design` skill handles it: verify identity and role, run `tools.preview`,
  fetch the branch and stop if it moved in a way that cannot be combined without
  conflict (no force push), list the changes since your last save, and ask the person
  for a short reason on each removal or rejection and for explicit confirmation.
- Then it commits only `models/` files with the `Co-design:` trailer, pushes to the PR
  branch, and posts one PR comment: kept, rejected, added, and the reasons.
- It never marks the PR ready, approves or merges. The DA decides as today.

### 4. Between meetings

Any person runs the same skill with the PR number and sees the marks since the last
saved session, edits and saves. Every save is a commit by the person who made it.

### 5. Stage 3 (optional)

The guarded save button (approach B), built only if the pasted line proves clumsy.

## Decided by the user

- No real-time sync: the DA drives the editor and shares the screen.
- Everyone who collaborates edits, using the editor on their own clone; project team
  members are technical enough for that.
- Git and GitHub stay the record, and the DA formally approves.
- Save through the assistant first (approach A), the button later only if needed.

## My calls (the user can change these)

- "Since" is the author's own newest commit (see Approaches); saved sessions still carry
  a `Co-design:` trailer as a record.
- Opening needs a clean working tree or the person's agreement to switch; no
  worktree support in stage 1.
- Decision reasons are asked for removals and rejections only, not for every change.
- Each push reruns the PR checks and the AI review as it does today; nothing is
  changed there, and the "three failed reviews" rule is untouched.
- Skill name `co-design`; flag name `--since`.

## Left to the builder

- The exact mark styling (built as `◆` with a dotted underline).
- Whether "revert this to `main`" per element fits in stage 1 or 2.
- How the skill combines a moved branch with local changes (rebase or merge), within
  the rule that a force push and a silent overwrite are never allowed.
- The exact wording of the hand-off line and the PR comment.
- Tests: `since` marks in `erd_data`/`erd_session` with fixtures; the new skill text in
  `tests/test_skills.py`; the node tests for the new panel section.
- Docs: `docs/erd-editor.md`, a short `docs/co-design.md`, and the release note.

## Stages

1. `--since` (own newest commit), the since-marks and panel list, the `co-design` skill
   (open only). Built.
2. Save through the assistant: second hand-off box, commit with trailer, push, PR note.
   Built.
3. Optional guarded save button.
