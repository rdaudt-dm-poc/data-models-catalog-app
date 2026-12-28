# Start-session skill and status helper Implementation Plan

**Status (checked 2026-12-27):** Built (v0.4.0). Checkboxes below were not ticked during the work.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A read-only `tools/session_status.py` that reports the state of a modeling session, and a `start-session` skill that syncs the models repository and acts on that report.

**Architecture:** `gather()` builds one JSON-able dict from `git` and `gh`. Every external command goes through one injectable `run` callable, so tests stub the output. `gh pr list --author @me --state all` is fetched once and feeds `open_prs`, `recent_prs` and `merged_branches`. The skill (Markdown) does the confirming and the mutating steps.

**Tech Stack:** Python 3 stdlib (`subprocess`, `json`, `argparse`), PyYAML (already a dependency), pytest. Spec-style code in `tools/decisions.py` (`_gh`) and `tools/paths.py` is the pattern to follow.

**Spec:** `docs/superpowers/specs/2026-12-08-start-session-design.md`

## Global Constraints

- The helper never writes: no `git` or `gh` command that changes anything (no `fetch`, `switch`, `pull`, `branch -d`, `pr create`).
- Commands run with `cwd=tools.paths.models_root()`; people and pin data come from there and `APP_ROOT` as noted per task.
- Errors never raise out of `gather()`; they go in `errors` as `{"code": str, "message": str}`. Codes: `not_signed_in`, `identity_mismatch`, `github_unreachable`. `main()` always exits 0 and prints one JSON object.
- Recent window: 14 days (builder call recorded in the spec).
- Skill description starts with `Use when` (enforced by `tests/test_skills.py`); no document names a rule from `standards/rules.yaml`; every `-m tools.X` a document runs must exist.
- Never delete a branch with unpushed commits or an open PR; never switch accounts.
- Work on a branch `feat/start-session`, PR to `main`; the PR description says the change reaches the models repository only on a pin move. Run tests with `.venv/Scripts/python -m pytest -q`.

## Review Focus

- Detached HEAD: `tree.branch` is `""`, not a crash. (Task 1)
- `app.pin` absent: `app_pin` is `null`. (Task 1)
- The user is missing from `people.yaml`: treated as not a DA, no `review_requests` key content. (Task 4)
- Commits added locally after the PR was merged: the branch is not a cleanup candidate. (Task 3)
- A PR with no checks at all: `ci` is `"none"`, not `"passing"`. (Task 2)

---

### Task 1: Helper core: runner, identity, tree, pin, errors, CLI

**Files:**
- Create: `tools/session_status.py`
- Test: `tests/test_session_status.py`

**Interfaces:**
- Produces:
  - `Run = Callable[[list[str]], subprocess.CompletedProcess]`
  - `_run(cmd: list[str]) -> subprocess.CompletedProcess`: real runner, `cwd=models_root()`, `capture_output=True, encoding="utf-8"`, never raises on a non-zero code; a missing executable returns a `CompletedProcess` with `returncode=127`.
  - `gather(run: Run = _run, now: datetime | None = None) -> dict` with keys `identity, tree, app_pin, merged_branches, open_prs, recent_prs, review_requests, errors`. This task fills `identity`, `tree`, `app_pin`, `errors`; the other four are `[]` until later tasks.
  - `identity`: `{"login": str|None, "remote_user": str|None, "expected": str|None, "matches": bool|None}`. `matches` is `None` when `DMC_EXPECTED_LOGIN` is unset, else whether `login` and `remote_user` both equal it.
  - `tree`: `{"branch": str, "dirty": bool, "unpushed": list[str]}` (`unpushed` = local branch names ahead of their upstream or never pushed, via `git for-each-ref`).
  - `app_pin`: contents of `models_root()/"app.pin"` parsed with `tools.paths.parse_pin`, or `None` if the file is absent.
  - `main() -> int`: prints `json.dumps(gather(), indent=2)`, returns 0.
- A shared test helper in the test file: `fake_run(table: dict[tuple, tuple[int, str]]) -> Run` returning `CompletedProcess(args, rc, stdout, "")` for a listed command tuple and `(1, "")` otherwise. Later tasks reuse it.

- [ ] **Step 1: Write failing tests** in `tests/test_session_status.py`:
  - `test_identity_matches_when_login_and_remote_user_equal_the_expected_login` (monkeypatch `DMC_EXPECTED_LOGIN=roquedaudt`; `gh api user --jq .login` → `roquedaudt\n`; `git remote get-url origin` → `https://roquedaudt@github.com/o/r.git`; assert `matches is True`).
  - `test_identity_mismatch_is_an_error_and_skips_remote_reads` (login `rdaudt`, expected `roquedaudt`; assert `matches is False`, an `identity_mismatch` error, and `gather` issued no `gh pr` command: the fake records calls).
  - `test_signed_out_gh_is_a_not_signed_in_error` (the `gh api user` entry returns code 1).
  - `test_expected_login_unset_gives_matches_none_and_no_error`.
  - `test_tree_reports_branch_dirty_and_unpushed` (`git branch --show-current` → `model/x`; `git status --porcelain` → ` M a.yaml`; for-each-ref line showing `model/x` as `[ahead 2]` and another branch with no upstream).
  - `test_detached_head_gives_an_empty_branch`.
  - `test_missing_app_pin_is_null_and_present_pin_is_parsed` (tmp repo via `DMC_MODELS_ROOT`, `sha` of 40 `a`).
  - `test_main_prints_json_and_returns_zero` (monkeypatch `gather` to return `{"errors": []}`; capsys).
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_session_status.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** the interfaces above in `tools/session_status.py`. Pick the exact commands: `gh api user --jq .login`, `git remote get-url origin`, `git branch --show-current`, `git status --porcelain`, `git for-each-ref --format=%(refname:short)|%(upstream:track) refs/heads`. Take `remote_user` from the userinfo part of an HTTPS remote URL (`None` otherwise). Ahead is `track` containing `ahead`; never-pushed is an empty upstream plus commits not on any remote (`git rev-list --count <b> --not --remotes` > 0). Module docstring states "read-only". Add `if __name__ == "__main__": raise SystemExit(main())`.
- [ ] **Step 4: Run** the same tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: session_status helper core (identity, tree, pin)`.

### Task 2: Pull requests: open and recent

**Files:**
- Modify: `tools/session_status.py`
- Test: `tests/test_session_status.py`

**Interfaces:**
- Consumes: `Run`, `gather`, `fake_run`, the identity gate from Task 1.
- Produces:
  - `fetch_my_prs(run: Run) -> list[dict]`: one call, `gh pr list --author @me --state all --limit 100 --json number,title,state,headRefName,headRefOid,isDraft,mergedAt,closedAt,reviewDecision,mergeStateStatus,statusCheckRollup,url`. Raises `GitHubUnreachable` (new exception) on non-zero code.
  - `ci_state(rollup: list[dict]) -> str`: `"none"` for empty; `"failing"` if any `CheckRun` with conclusion in `FAILURE, TIMED_OUT, CANCELLED, ACTION_REQUIRED` or `StatusContext` with state in `FAILURE, ERROR`; else `"pending"` if any `CheckRun` status not `COMPLETED` or `StatusContext` state `PENDING`; else `"passing"`.
  - `open_prs` items: `{"number", "title", "url", "branch", "draft", "ci", "review", "behind", "conflicts"}` where `review` is `approved | changes_requested | pending` (from `reviewDecision`; empty or `REVIEW_REQUIRED` → `pending`), `behind` is `mergeStateStatus == "BEHIND"`, `conflicts` is `== "DIRTY"`.
  - `recent_prs` items: `{"number", "title", "url", "outcome", "when"}` with `outcome` `merged | closed`, for PRs merged or closed within 14 days of `now`.
  - `gather` calls `fetch_my_prs` only when identity gave no error; `GitHubUnreachable` becomes a `github_unreachable` error.
- [ ] **Step 1: Write failing tests:** `test_ci_state_none_for_no_checks` (Review Focus), `test_ci_state_failing_pending_passing` (parametrized over mixed CheckRun and StatusContext), `test_open_prs_map_review_behind_and_conflicts`, `test_recent_prs_only_inside_fourteen_days_with_injected_now`, `test_unreachable_github_is_an_error_not_a_crash`.
- [ ] **Step 2: Run** the new tests. Expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above. Parse `mergedAt` / `closedAt` ISO timestamps with `datetime.fromisoformat` (replace trailing `Z`). Keep the fetched list in `gather` for Task 3.
- [ ] **Step 4: Run** the full file. Expected: PASS.
- [ ] **Step 5: Commit** `feat: session_status reports open and recent pull requests`.

### Task 3: Merged branches (cleanup candidates)

**Files:**
- Modify: `tools/session_status.py`
- Test: `tests/test_session_status.py`

**Interfaces:**
- Consumes: the PR list from `fetch_my_prs`; the branch list from Task 1's `for-each-ref` (extend it to also return each branch's tip sha via `%(objectname)`).
- Produces: `merged_branches(branches: list[dict], prs: list[dict], current: str) -> list[dict]` with items `{"branch", "reason", "pr_number"}`; `reason` is `pr_merged` or `upstream_gone`.
- Rules (these decide the behavior):
  - Never the current branch or `main`.
  - Excluded if any open PR has that `headRefName`.
  - Excluded if it is ahead of its upstream.
  - `pr_merged`: a MERGED PR has that `headRefName` **and** its `headRefOid` equals the local tip. A different tip means commits were added after the merge: excluded.
  - `upstream_gone`: track is `[gone]` and no merged PR matches and no open PR exists. `pr_number` is `None`.
- [ ] **Step 1: Write failing tests:** `test_squash_merged_branch_is_a_candidate_by_pr_state`, `test_gone_upstream_without_a_pr_is_a_candidate_with_that_reason`, `test_branch_with_commits_added_after_the_merge_is_not_a_candidate` (Review Focus), `test_open_pr_branch_current_branch_and_main_are_never_candidates`, `test_branch_ahead_of_its_upstream_is_not_a_candidate`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `merged_branches` as a pure function and wire it into `gather`.
- [ ] **Step 4: Run** the full file. Expected: PASS.
- [ ] **Step 5: Commit** `feat: session_status lists merged branches safe to clean up`.

### Task 4: Review requests for data architects

**Files:**
- Modify: `tools/session_status.py`
- Test: `tests/test_session_status.py`

**Interfaces:**
- Consumes: `identity.login`; `APP_ROOT/"config"/"people.yaml"` (map of login → `da | project`).
- Produces:
  - `is_da(login: str | None, people_path: Path = APP_ROOT / "config" / "people.yaml") -> bool`.
  - `review_requests` items `{"number", "title", "url", "author"}` from `gh pr list --search review-requested:@me --state open --json number,title,url,author`, fetched only when `is_da`.
- [ ] **Step 1: Write failing tests:** `test_da_gets_review_requests`, `test_project_member_gets_none_and_no_gh_search_call`, `test_login_missing_from_people_yaml_is_not_a_da` (Review Focus; the people file is a tmp file passed to `is_da`).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `is_da` and wire the search into `gather`, after the identity gate, with the same `github_unreachable` handling.
- [ ] **Step 4: Run** the full file. Expected: PASS.
- [ ] **Step 5: Commit** `feat: session_status lists review requests for data architects`.

### Task 5: The skill and its wiring

**Files:**
- Create: `authoring/skills/start-session/SKILL.md`
- Modify: `authoring/CLAUDE.md` (the "Which skill to use" table)
- Modify: `tests/test_skills.py` (add `"start-session"` to `AUTHORING`)
- Test: `tests/test_skills.py`

**Interfaces:**
- Consumes: the helper's JSON fields from Tasks 1-4, by name.
- Produces: a skill named `start-session` whose description starts `Use when` and names the phrase "start data modeling work session".
- Content of `SKILL.md` (each is a decision the implementer cannot guess):
  - Frontmatter `name: start-session`; description: `Use when the person asks to start a data modeling work session, or begins a session and wants to be brought up to date.`
  - Steps, in order, in plain words (no git jargon toward the person): (1) run `python -m tools.session_status`; stop and ask if `errors` has `identity_mismatch` or `not_signed_in` (explain, no remote reads or writes), or if `tree.dirty` or `tree.unpushed` is non-empty (never discard, stash only with consent); (2) note `app_pin`, then `git fetch --prune`, `git switch main`, `git pull --ff-only`; (3) if `app_pin` changed, run `scripts/bootstrap` and tell the person to restart Claude; (4) run the helper again and summarize open PRs (CI, review state, behind or conflicting), recent decisions, and, for a DA, `review_requests`; (5) offer to delete each `merged_branches` entry, per branch or all at once, with `git branch -d`; if it refuses, verify the PR is merged and ask again before `-D`; (6) end with "Resume one of these, or start something new?"; resuming switches to that branch.
  - States it reads only: it makes no remote write, and defers to the identity rule in `CLAUDE.md`.
- [ ] **Step 1: Write failing tests** in `tests/test_skills.py`: add `"start-session"` to `AUTHORING` (the existing parametrized tests then cover name, `Use when`, no rule names, tool existence, and `CLAUDE.md` naming it), plus `test_start_session_runs_the_helper_and_syncs_safely` asserting the skill text contains `python -m tools.session_status`, `--ff-only`, `scripts/bootstrap`, `restart`, and `git branch -d`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_skills.py -q`. Expected: FAIL.
- [ ] **Step 3: Write** `SKILL.md` per the content above, and add the row `| Start a work session: sync, open requests, cleanup | \`start-session\` |` to the `authoring/CLAUDE.md` table.
- [ ] **Step 4: Run** the full suite `.venv/Scripts/python -m pytest -q`. Expected: all PASS.
- [ ] **Step 5: Commit** `feat: start-session skill`. Open the PR to `main`; say in it that this reaches the models repository only on a pin move (`docs/releasing.md`).

## Self-review notes

- Spec coverage: helper fields (Tasks 1-4), error cases (Tasks 1-2, 4), skill flow, `CLAUDE.md` row, tests, PR wording (Task 5). Remote branch deletion and hooks stay out of scope.
- The spec's `merged_branches` "excluding unpushed commits or open PR" is made precise in Task 3 (tip must equal the merged PR's head).
- Names consistent across tasks: `fetch_my_prs`, `ci_state`, `merged_branches`, `is_da`, `fake_run`, `GitHubUnreachable`.
