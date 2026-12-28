# Configurable Deployment Implementation Plan

**Status (checked 2026-12-27):** Built (v0.10.0). Checkboxes below were not ticked during the work.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let someone who clones the app and models repositories enter their own organization, repository names, people and features in one place, check the result with a command, and follow a guide to adopt the solution.

**Architecture:** Deployment values move to `config/project.yaml` in the models repository. A new `tools/project_config.py` reads it (falling back to the app's `config/people.yaml` during a transition). `tools/configure.py` writes the file-based settings (`configure`) and reports gaps locally and on GitHub (`configure --check`, read-only, printing the commands a person runs). GitHub-side objects (rulesets, team) become committed definitions. The notify workflows read the DA list from the file instead of a hard-coded login.

**Tech Stack:** Python 3.12, PyYAML, pytest, `gh` CLI (injected in tests), GitHub Actions YAML.

**Spec:** `docs/superpowers/specs/2026-12-25-configurable-deployment-design.md`

## Global Constraints

- Two repositories: app (`D:\projects\dmc-app`, branch `feat/configurable-deployment`) and models (`D:\projects\dmc-da`, branch `feat/configurable-deployment`, created in Task 12).
- No new runtime dependency. No change to GitHub from code: the tools only read and print commands.
- `config/project.yaml` is read from the models root, and in CI from `main`, never from the pull request.
- Changes to `config/people.yaml` or `schema/`, `standards/`, `platforms/`, `lineage/` are called out in the pull request.
- Commit trailer: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. **Push, open a pull request, tag, release and merge only when the user says so.** The models repository pull request needs a data architect's approval and the AI review.
- Shell commands are prefixed with `rtk` where practical. Python is `.venv/Scripts/python`.
- Sample identities in tests: `alice` (da), `bob` (project), organization `example-org`.

## Review Focus

- A project file with an unknown role, a missing `da`, or a duplicate login must fail validation with a message that names the key.
- `configure` run twice with the same answers changes nothing; with different answers it refuses without `--force` and shows the diff.
- A pull request that edits `config/project.yaml` must not change who the notify workflows or the checks treat as a DA until it is merged.
- `configure --check` without `gh`, or with `gh` signed out, must report file-level findings and say the GitHub-side checks were skipped, not crash or pass silently.
- Logins are case-insensitive on GitHub: `Alice` in the file and `alice` in an event must match.

---

## File structure

| File | Responsibility |
|---|---|
| `tools/project_config.py` | Read and validate `config/project.yaml`; `people`, `da_logins`, `is_da`; fallback to the app's `people.yaml` |
| `tools/configure.py` | `Answers`, file rendering, `configure` CLI, `--check` (file-level and GitHub-side) |
| `tools/github_defs.py` | Render and compare ruleset and team definitions |
| `config/project.example.yaml`, `config/people.example.yaml` | Examples the app ships |
| `tests/test_project_config.py`, `tests/test_configure.py`, `tests/test_github_defs.py`, `tests/test_no_personal_identifiers.py` | Tests |
| Models repo: `config/project.yaml`, `config/github/…`, `scripts/configure.ps1|.sh`, workflow edits | Task 12 onward |
| `docs/adopting.md` | End-to-end guide (Task 16) |

---

### Task 1: Guard test and neutral test samples

**Files:** Create `tests/test_no_personal_identifiers.py`. Modify `tests/test_activity.py`, `tests/test_review.py`, `tests/test_session_status.py`.

**Interfaces:** Produces `FORBIDDEN = ("rdaudt", "roquedaudt")` and `ALLOWED_PATHS` in the guard test; later tasks add paths only through a ledger ruling.

- [ ] **Step 1: Write the failing test** `test_no_personal_identifiers_in_tracked_files`: for each path from `git ls-files` that is text, assert none of `FORBIDDEN` appears (case-insensitive), except paths in `ALLOWED_PATHS` = the guard test itself, `docs/demo-setup.md` (worked example), `docs/system-design.md` (frozen copy) and everything under `docs/superpowers/` (history), and `config/people.yaml` until Task 5 replaces it. Print the offending `path:line` list in the assertion message.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_no_personal_identifiers.py -q`. Expected: FAIL listing tests, docs and README.
- [ ] **Step 3: Replace** `rdaudt` with `alice` and `roquedaudt` with `bob` in the three test files (including `DMC_EXPECTED_LOGIN` values and the `people(...)` strings).
- [ ] **Step 4: Run** the three test files. Expected: PASS. The guard still fails on docs (fixed in Task 2).
- [ ] **Step 5: Commit** `test: neutral sample identities, guard against personal identifiers`.

### Task 2: Placeholders in the documents

**Files:** Modify `README.md`, `CLAUDE.md`, and every `docs/*.md` (not `demo-setup.md`, not under `docs/superpowers/`) that the guard lists.

**Interfaces:** Produces the placeholder vocabulary used from here on: `<org>`, `<models-repo>`, `<app-repo>`, `<da-login>`. Documents that gave concrete clone URLs use them.

- [ ] **Step 1: Run the guard** and take its list as the work list. Expected: FAIL.
- [ ] **Step 2: Edit** each file: `rdaudt-dm-poc/data-models-catalog-app` becomes `<org>/<app-repo>`, `rdaudt-dm-poc/data-models-catalog` becomes `<org>/<models-repo>`, a login becomes `<da-login>`. Add one sentence to `README.md` saying what the placeholders stand for and that the demo's own values are in `docs/demo-setup.md`. Keep links to real URLs out of the README's prose; the badge-style link to the repository becomes plain text with placeholders.
- [ ] **Step 3: Run** the guard. Expected: PASS except `config/people.yaml`, which is allowed.
- [ ] **Step 4: Run** the full suite once (`CI=1 .venv/Scripts/python -m pytest -q`). Expected: all pass (documents are read by a few tests; fix any that look for a literal).
- [ ] **Step 5: Commit** `docs: placeholders instead of personal accounts`.

### Task 3: Project configuration reader

**Files:** Create `tools/project_config.py`, `tests/test_project_config.py`.

**Interfaces — Produces:**
```python
PROJECT_FILE = "config/project.yaml"
ROLES = ("da", "project")
def load_project(models: Path | None = None) -> dict   # {} when the file is absent
def validate_project(data: dict) -> list[str]            # human-readable problems, [] when valid
def people(models: Path | None = None) -> dict[str, str]  # login (lower-cased) -> role
def da_logins(models: Path | None = None) -> list[str]
def is_da(login: str | None, models: Path | None = None) -> bool
```
`models` defaults to `paths.models_root()`. When the models file is absent or has no `people`, `people()` falls back to the app's `config/people.yaml` (logins lower-cased) and sets nothing else. Keys of `project.yaml`: `org`, `models_repo`, `app_repo`, `da_team`, `features` (`ai_review`, `erd_preview`, `telegram`: booleans), `people`.

- [ ] **Step 1: Write the failing tests** with a tmp models root: valid file parses; `validate_project` reports unknown role (`people.carol: "owner"`), no `da`, a non-boolean feature, empty `org`, a repo name containing `/`; logins are lower-cased and `is_da("Alice")` is true for `alice: da`; absent file falls back to the app file; `is_da(None)` is false.
- [ ] **Step 2: Run** `pytest tests/test_project_config.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `tools/project_config.py` as specified; use `yaml.safe_load`; never raise on a missing file.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: project configuration reader`.

### Task 4: Use it everywhere people were read

**Files:** Modify `tools/routing.py`, `tools/decisions.py`, `tools/activity.py`, `tools/session_status.py`; their tests.

**Interfaces — Consumes:** Task 3. Each call site stops reading `PEOPLE`/`APP_ROOT/config/people.yaml` directly and calls `project_config.people()`. The module constants `PEOPLE` stay (pointing at the app's fallback file) so existing monkeypatching in tests keeps working; `session_status.is_da(login, people_path=None)` keeps its signature and delegates when `people_path` is None.

- [ ] **Step 1: Write the failing tests:** for each of routing, decisions, activity and session_status, a test that sets `DMC_MODELS_ROOT` to a tmp dir holding `config/project.yaml` with `alice: da` and asserts `alice` is treated as a DA while the app's `people.yaml` (which lists others) is ignored; plus a test that with no models file the app fallback still works.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Replace** the four reads with `project_config.people()`.
- [ ] **Step 4: Run** the four modules' test files and `test_pin_review.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: roles come from the models repository's project configuration`.

### Task 5: Examples shipped with the app

**Files:** Create `config/project.example.yaml`. Modify `config/people.yaml` (header comment says it is the transition fallback and is superseded by the models repository's `config/project.yaml`), `tests/test_no_personal_identifiers.py` (remove `config/people.yaml` from the allow list by changing its content to `alice`/`bob`).

**Interfaces:** `project.example.yaml` passes `validate_project` after the placeholders are replaced; a test loads it and asserts the only problems reported are the placeholders (`org: your-org`).

- [ ] **Step 1: Write the failing test** `test_example_is_valid_apart_from_placeholders`: load the example, replace `your-org`, `your-da-login`, assert `validate_project == []`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Write** the example with every key documented in comments; set `config/people.yaml` to `alice: da` / `bob: project` (the demo's real values move to the models repository in Task 13).
- [ ] **Step 4: Run** the full suite. Expected: PASS (tests that read people use fixtures).
- [ ] **Step 5: Commit** `feat: project configuration example; neutral fallback people file`. The pull request calls out the `config/people.yaml` change.

### Task 6: `configure` core: render files from answers

**Files:** Create `tools/configure.py`, `tests/test_configure.py`.

**Interfaces — Produces:**
```python
@dataclass
class Answers: org: str; models_repo: str; app_repo: str; da_team: str; first_da: str; features: dict[str, bool]; people: dict[str, str]
def render_project(a: Answers) -> str                    # config/project.yaml text
def render_codeowners(a: Answers) -> str                 # "* @<org>/<da_team>\n"
def render_pin(existing: str, a: Answers) -> str         # replaces only the repo: line
def plan(a: Answers, models: Path) -> dict[str, str]     # relative path -> new text
def diff(plan_: dict[str, str], models: Path) -> str     # unified diff against the files on disk
```
`render_pin` keeps `sha:`, `tag:` and comments untouched. `people` always contains `first_da: da`.

- [ ] **Step 1: Write the failing tests:** rendering round-trips through `load_project`/`validate_project`; `render_pin` changes only the `repo:` line of a sample pin; `plan` twice on its own output yields an empty `diff`; logins are lower-cased.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the functions; YAML written with `yaml.safe_dump(sort_keys=False)` plus a fixed header comment.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: configure renders the deployment files`.

### Task 7: `configure` command

**Files:** Modify `tools/configure.py`, `tests/test_configure.py`.

**Interfaces — Produces:** `main(argv: list[str] | None = None) -> int`; `python -m tools.configure [--answers FILE] [--force] [--models PATH]`. Prompts use `input()` via an injectable `ask: Callable[[str, str | None], str]`. Exit codes: 0 written or nothing to change, 1 refused (existing differing values, no `--force`), 2 invalid answers.

- [ ] **Step 1: Write the failing tests** (tmp models root, `--answers` YAML file): writes the three files; second run with the same answers exits 0 and changes nothing; a run with a different `org` exits 1 and prints the diff, leaves files untouched; with `--force` it rewrites; invalid answers (empty org, `da_team` with a slash) exit 2 naming the field; interactive mode with a scripted `ask` yields the same files.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the CLI on top of Task 6; defaults come from existing `project.yaml`, then from the git `origin` URL when parsable.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: configure command`.

### Task 8: `configure --check`, file level

**Files:** Modify `tools/configure.py`, `tests/test_configure.py`.

**Interfaces — Produces:** `@dataclass Finding: level: str ("error"|"warning"|"ok"); where: str; message: str; fix: str | None`; `check_files(models: Path) -> list[Finding]`; CLI `--check` prints one line per finding (`error  config/project.yaml: no data architect listed`, then `fix: …`) and exits 1 when any error exists.

Checks: file present and valid (Task 3); placeholders left (`your-org`, `your-da-login`); `CODEOWNERS` first rule equals `* @<org>/<da_team>`; `app.pin` repo equals `<org>/<app_repo>` (warning only: a deployment may point at the upstream app on purpose); feature `telegram` true but `.github/workflows/notify-pr.yml` absent (warning); a login in `project.yaml` listed twice differing in case (error).

- [ ] **Step 1: Write the failing test per check,** plus `test_clean_deployment_has_no_errors`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** `check_files` and the `--check` flag (file level only for now; prints `GitHub-side checks: not run` until Task 9).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: configure --check, file level`.

### Task 9: `configure --check`, GitHub side

**Files:** Modify `tools/configure.py`, `tests/test_configure.py`.

**Interfaces — Consumes:** `Run = Callable[[list], subprocess.CompletedProcess]` as in `tools/session_status.py`. **Produces:** `check_github(models: Path, run: Run) -> list[Finding]`.

Checks via `gh api` (reads only): `gh auth status` succeeds, else one warning `GitHub-side checks skipped: gh is not signed in` and return; organization exists; both repositories exist; team `<da_team>` exists and each `da` login is a member (`gh api orgs/<org>/teams/<slug>/members`); repository variables `APP_CLIENT_ID` (and `APP_SLUG`) and secrets `APP_PRIVATE_KEY`, `ANTHROPIC_API_KEY` (plus `TELEGRAM_BOT_TOKEN`, `CHAT_DA`, `CHAT_MEMBER` when `telegram` is on) are listed by `gh variable list` / `gh secret list`; rulesets compared in Task 11. Each gap carries `fix`, the exact `gh` command with `<org>`/repo substituted (secrets: `gh secret set NAME -R <org>/<models_repo>`, never with a value).

- [ ] **Step 1: Write the failing tests** with a scripted `run`: gh signed out gives the skipped warning and no crash; missing team, missing member, missing secret and missing variable each produce the right finding and `fix`; everything present produces only `ok` findings.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** `check_github`; the CLI runs file level then GitHub level, printing both; exit 1 on any error.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: configure --check, GitHub side`.

### Task 10: GitHub-side definitions

**Files:** Create `tools/github_defs.py`, `tests/test_github_defs.py`.

**Interfaces — Produces:**
```python
def render_ruleset(template: dict, ctx: dict) -> dict      # replaces {{da_team_id}}, {{org}}, {{models_repo}} strings
def ruleset_diff(live: dict, wanted: dict) -> list[str]     # differences in rules, bypass actors, enforcement; names only, no ids
def team_commands(org: str, team: str, members: list[str]) -> list[str]   # gh api commands to create the team and add members
```
Templates live in the models repository under `config/github/rulesets/*.json` (Task 14); this task works on dictionaries so the app needs no copy.

- [ ] **Step 1: Write the failing tests:** placeholders are replaced everywhere in nested structures; `ruleset_diff` ignores `id`, `created_at`, `updated_at`, `_links`; differing `required_status_checks` are reported by check name; `team_commands` produces one `gh api -X PUT orgs/<org>/teams/<team>/memberships/<login>` per member.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: render and compare GitHub ruleset definitions`.

### Task 11: Check rulesets in `--check`

**Files:** Modify `tools/configure.py`, `tests/test_configure.py`.

**Interfaces — Consumes:** Tasks 9 and 10. `check_github` additionally reads `config/github/rulesets/*.json` from the models root, fetches `gh api repos/<org>/<models_repo>/rulesets` and each ruleset by id, renders the templates with `{da_team_id}` from `gh api orgs/<org>/teams/<slug>`, and reports missing or differing rulesets. `fix` prints the `gh api -X POST|PUT repos/<org>/<models_repo>/rulesets[/<id>] --input config/github/rulesets/<file>` command (after rendering to a temp file named in the message).

- [ ] **Step 1: Write the failing tests** with scripted `run`: a missing ruleset, a differing one, a matching one.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** A models root without `config/github/rulesets` yields one warning, not an error.
- [ ] **Step 4: Run** the new tests and the full suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat: configure --check compares rulesets`. **Stop point:** the app repository pull request for Tasks 1 to 11 is ready; ask the user before pushing.

### Task 12: Models repository: configuration file and DA list in workflows

**Files (repository `D:\projects\dmc-da`, new branch `feat/configurable-deployment` from `origin/main`):** Create `config/project.yaml`. Modify `.github/workflows/notify-pr.yml`, `.github/workflows/notify-review.yml`, `tests/test_workflows.py`.

**Interfaces:** `config/project.yaml` holds the demo's current values (`org: rdaudt-dm-poc`, `models_repo: data-models-catalog`, `app_repo: data-models-catalog-app`, `da_team: data-architects`, the two logins, `features`). Each notify job gets a first step `id: da` that checks out `main` with `sparse-checkout: config/project.yaml` and sets output `logins` (lower-cased, comma-separated, each login that has role `da`) using an `awk` block that reads the `people:` mapping (no PyYAML on the runner). Conditions that compared to `'rdaudt'` use `contains(format(',{0},', steps.da.outputs.logins), format(',{0},', lower(<login>)))`. The GitHub App id `5986108` in `notify-review` becomes `vars.APP_SLUG` compared with `github.event.check_run.app.slug`.

- [ ] **Step 1: Write the failing tests** in `tests/test_workflows.py`: neither notify file contains a literal login or the number `5986108`; both contain the `da` step reading `config/project.yaml`; the awk snippet, extracted from the workflow text and run on a sample file (`alice: da`, `bob: project`, mixed case), prints `alice`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_workflows.py -q` in the models repository. Expected: FAIL.
- [ ] **Step 3: Edit** the two workflows and add `config/project.yaml`.
- [ ] **Step 4: Run** the models repository's tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: DA list and app identity come from config/project.yaml`. The pull request must say that `.github/workflows/` changes and that `APP_SLUG` must be created as a repository variable before merge.

### Task 13: Models repository: scripts and files that name the demo

**Files (models repository):** Modify `scripts/init.ps1`, `README.md`, `tests/test_workflows.py` (the `rdaudt-dm-poc` assertion becomes a check that no workflow names an organization). Create `scripts/configure.ps1`, `scripts/configure.sh`.

**Interfaces:** `scripts/configure.sh [args]` runs `scripts/bootstrap.sh` when `.app` is missing, then `.venv/bin/python -m tools.configure "$@"` (Windows: `.venv/Scripts/python`); `.ps1` equivalent. `scripts/init.ps1` takes `-Login` (mandatory) instead of the literal.

- [ ] **Step 1: Write the failing tests:** `configure.sh` and `configure.ps1` exist and mention `tools.configure`; `init.ps1` has no literal login; README has no personal identifiers (same guard idea, list defined in the test).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the scripts and doc edits.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: configure launchers, neutral init script and README`.

### Task 14: Models repository: GitHub-side definitions

**Files (models repository):** Create `config/github/rulesets/{log-history,log-writers,model-integrity,review-gate}.json`, `config/github/team.yaml`, `config/github/README.md`.

**Interfaces:** Each ruleset JSON is the live definition exported with `gh api repos/<org>/<models_repo>/rulesets/<id>` (read only), with `id`, timestamps and `_links` removed, and the team id replaced by `{{da_team_id}}`. `team.yaml` lists `name`, `privacy`, and that members are the `da` logins of `config/project.yaml`. `README.md` lists the apply commands and the required variables and secrets.

- [ ] **Step 1: Write the failing test:** the four files exist and parse; each has `name`, `target`, `enforcement`, `rules`; no file contains a numeric team id; the set of names equals the live rulesets listed by `gh api` (the test only checks the file set; live comparison is `configure --check`).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Export** the four live rulesets with `gh api` (read only), strip the fields, replace the team id, write the files; write `team.yaml` and the README.
- [ ] **Step 4: Run** the models tests, then `python -m tools.configure --check` from the models repository against the live organization with the new app code. Expected: no `error` for rulesets (a ruleset diff is a bug in Task 10 or 14; fix it there).
- [ ] **Step 5: Commit** `feat: GitHub-side definitions as files`.

### Task 15: Release, pin move and pull requests

**Files:** app `CHANGELOG`-style notes in `docs/releasing.md` only if the project keeps them there; `app.pin` in the models repository.

- [ ] **Step 1:** Run the full suites in both repositories. Expected: all pass.
- [ ] **Step 2 (needs the user's go-ahead):** push `feat/configurable-deployment` in the app repository and open the pull request. The description calls out `config/people.yaml` and the new `config/project.yaml` handling, and links the spec.
- [ ] **Step 3 (user merges):** after the merge, tag the app release (`v0.10.0`) per `docs/releasing.md`, ask first.
- [ ] **Step 4 (needs the user's go-ahead):** in the models repository move `app.pin` to the new tag, push, and open the pull request that also carries Tasks 12 to 14. It needs a `/decision` or a DA approval and the AI review. Before merging, create the repository variable `APP_SLUG` (print the command; the user runs it).
- [ ] **Step 5:** note in the ledger that removing the app's `config/people.yaml` fallback is a later release, after every deployment has a `config/project.yaml`.

### Task 16: Adoption guide and documents

**Files:** Create `docs/adopting.md`. Modify `README.md`, `docs/demo-notifications.md`, `docs/releasing.md`, `docs/user-guide-da.md`, and `docs/system-design.html` if it exists on this branch (otherwise ledger it as a follow-up for the page's pull request).

**Interfaces:** `docs/adopting.md` sections, in order: Prerequisites; Create the organization and repositories; Clone both and run `scripts/configure` (with `--answers` example); Apply the GitHub-side definitions (team, rulesets); Create the GitHub App (permissions the workflows need, the variable and secret names, and where each is used); Set secrets and variables; Enable optional features (Telegram points to `docs/demo-notifications.md`); First pull request; Keep `configure --check` clean; Updating to a new app release.

- [ ] **Step 1: Write the failing test** `test_adopting_guide_covers_every_secret_and_variable`: every `secrets.X` and `vars.X` name used in a sample of the workflow names (a fixed list in the test: `ANTHROPIC_API_KEY`, `APP_PRIVATE_KEY`, `APP_CLIENT_ID`, `APP_SLUG`, `TELEGRAM_BOT_TOKEN`, `CHAT_DA`, `CHAT_MEMBER`) appears in `docs/adopting.md`; the guide mentions each `configure` flag (`--answers`, `--force`, `--check`); the README links it.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Write** the guide and the edits; `docs/demo-notifications.md` step 4 becomes "set the DA in `config/project.yaml`" instead of editing workflow conditions.
- [ ] **Step 4: Run** the full suite. Expected: PASS.
- [ ] **Step 5: Commit** `docs: adopting the solution in your own organization`. **Stop point:** ask the user before pushing the documentation pull request.
