# Start-session skill and status helper: design

Status: approved in conversation, 2026-12-08.

## Intent

A project team member starts a modeling session today by running `git switch main`
and `git pull`, then launching Claude Code. They should instead be able to say
"start data modeling work session" and have the assistant do it, then tell them
what needs attention: open pull requests, recent decisions and stale branches.
The users work in business language, so the assistant handles Git and GitHub and
reports in plain words.

## Goals

- One request syncs the models repository to the latest `main` safely.
- The assistant reports the user's open PRs (CI, review state, behind or conflicting),
  recent merged or closed PRs, and local branches that can be cleaned up.
- Cleanup is offered, never done without confirmation.
- The state-gathering is deterministic, tested code, not improvised git commands.

## Non-goals

- No automatic behavior at launch (no `SessionStart` hook). Runs on request only.
- No remote branch deletion. Enabling GitHub's "automatically delete head branches"
  on the models repository covers that and is a repository setting, not code.
- No writes in the helper.

## Anti-goals

- Never discard uncommitted or unpushed work. Never stash without consent.
- Never delete a branch with unpushed commits or an open PR.
- Never switch accounts or use another user's credentials (existing rule in
  `authoring/CLAUDE.md`).

## Constraints

- The skill and `authoring/CLAUDE.md` reach the models repository only through the
  `app.pin` mechanism: changes here take effect there only after a data architect
  approves a pin move. The PR must say so (see `docs/releasing.md`).
- The session loads skills and guidance at launch. If the pull changes `app.pin`,
  the session holds stale ones: re-bootstrap and ask the user to restart Claude.
- `git branch --merged` is unreliable under squash merges, so merged state comes
  from GitHub PR state, not branch ancestry.
- Tools use `tools/paths.py` for the models root (`DMC_MODELS_ROOT` or cwd).

## Approaches

1. **Skill plus read-only helper script (chosen).** Deterministic, testable
   gathering; Claude does the confirming and the mutating steps.
2. Prose-only skill. Rejected: Claude improvises git and `gh` commands, so output
   varies and nothing is testable.
3. `SessionStart` hook. Rejected: the user wants it on request, and a hook should
   not delete anything.

## Design

### Helper: `tools/session_status.py`

`python -m tools.session_status` prints JSON and changes nothing. It uses `git`
and `gh`.

| Field | Content |
|---|---|
| `identity` | `gh` login, remote identity, and whether they match `DMC_EXPECTED_LOGIN` |
| `tree` | current branch, dirty flag, unpushed commits |
| `app_pin` | current contents of `app.pin` |
| `merged_branches` | local branches whose PR is merged or whose upstream is `[gone]`, excluding branches with unpushed commits or an open PR |
| `open_prs` | the user's open PRs: CI state, review decision (approved, changes requested, pending), behind-main and conflict flags |
| `recent_prs` | the user's PRs merged or closed in the last 14 days |
| `review_requests` | PRs awaiting the user's review; only when `config/people.yaml` lists the user as a DA |
| `errors` | structured errors (see below) |

The 14-day window is a builder call: there is no "last session" state to compare
against.

Errors (`gh` not signed in, offline, wrong account) are reported in `errors`, not
raised. On an identity error Claude explains the blocker and makes no remote read
or write.

### Skill: `authoring/skills/start-session/SKILL.md`

The description is phrased to match "start data modeling work session". Flow, in
plain words with no git jargon:

1. Run the helper. If the tree is dirty or has unpushed work, stop and ask.
2. Record `app_pin`, then `git fetch --prune`, `git switch main`,
   `git pull --ff-only`.
3. If `app_pin` changed, run `scripts/bootstrap` and tell the user to restart Claude.
4. Run the helper again and summarize: open PRs with status, recent decisions,
   cleanup candidates.
5. Offer deletion of cleanup candidates, per branch or all at once. Delete with
   `git branch -d`. If that refuses (squash merge), verify the PR is merged and
   ask again before `-D`.
6. End with "Resume one of these, or start something new?" Resuming switches to
   that branch.

For a DA, the summary also lists `review_requests`.

### Wiring

- Add a `start-session` row to the "Which skill to use" table in `authoring/CLAUDE.md`.
- Tests in `tests/` run the helper against stubbed `git` and `gh` output: every
  field, squash-merged and `[gone]` branches, branches excluded for unpushed
  commits or open PRs, DA versus non-DA, and each error case.
- The PR description says the change reaches the models repository only on a pin
  move.

## Left to the builder

- JSON field naming and internal structure of the helper.
- How `gh` is invoked and stubbed in tests.
- Exact wording of the skill's plain-language summaries.
