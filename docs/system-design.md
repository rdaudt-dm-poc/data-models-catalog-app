> Superseded by [system-design.html](system-design.html), which is now the source of truth. This file is kept for reference and is no longer updated.

# Data models catalog: system design

Status as of 2026-12-24: app `v0.9.0`, models repository pinned to it (`app.pin`).
This document describes the system as built, then the parts that are planned or parked
(section 14).
Where a statement comes from a design document rather than from running code, it says so.
Details that have their own document are summarised here and linked, not repeated:

| Topic | Document |
|---|---|
| Releases and pin moves | `docs/releasing.md` |
| Adding a platform | `docs/adding-a-platform.md` |
| ERD viewer | `docs/erd-viewer.md` |
| ERD editor | `docs/erd-editor.md` |
| Co-design sessions | `docs/co-design.md` |
| User guides (team, data architects) | `docs/user-guide-team.md`, `docs/user-guide-da.md` |
| Decisions and the log | `docs/decisions-results.md`, `docs/superpowers/specs/2026-12-11-da-activity-alerts-and-log-design.md` |
| Demo, demo data and end-to-end walkthrough | `docs/demo-setup.md`, `docs/demo-script.md`, `docs/e2e-walkthrough.md`, `docs/demo-notifications.md` |
| Original design (Word) | `docs/data-model-as-code-poc-design.docx` |

## 1. Purpose and principles

**Purpose.** Hold an organisation's data models as files in git, so that a model change
is a pull request: drafted with help, checked automatically, reviewed by an AI that
only advises, and decided by a human data architect (DA).

**Principles** (each is visible in the code or the repository settings):

1. **Models are code.** One YAML file per table or view, one manifest per model, reviewed
   in a pull request. Git history is the audit trail.
2. **Checks advise, a person decides.** Deterministic rules and the AI review produce
   findings and a verdict. Only a DA approves. The assistant never approves or merges.
3. **One definition of a rule.** Rules exist only in `standards/rules.yaml`. Everything
   else (docs, assistant guidance, reviewer prompt) is generated from it or reads it.
4. **The enforcing code is pinned.** The models repository runs the app at the exact commit
   `app.pin` names. Changing what is enforced is itself a reviewed change.
5. **Untrusted input is data.** Pull request content (files, description, comments, names)
   is never executed, never reaches a shell, and reaches the AI only as numbered text with no tools.
6. **Platform-neutral core, platform-specific edges.** What a model file may contain, how files
   are named and what the assistant must know are per platform. SQL Server is the only
   platform today.
7. **Optional conveniences, never gates.** The ERD viewer and editor help people see and
   draft changes. Nothing requires them, and the editor never publishes.

**Non-goals** (as built): the system does not deploy DDL to a database, does not hold data,
and is not a live metadata catalog. The extractor reads SQL Server structure when a DA runs it and writes files. It does not classify personal data: every extracted column is `unclassified`, and PII tags are expected to come from OpenMetadata later (tracked in models issue #113).

## 2. Actors and roles

| Actor | Who | What they do |
|---|---|---|
| Project team member (`origin:project`) | Business or delivery people who need a model change | Describe a need to the assistant, agree the design, confirm submission. May use the ERD editor |
| Data architect (DA, `origin:da`) | Members of the `data-architects` team, listed as `da` in `config/people.yaml` | Review, approve or reject, record decisions, move the pin, approve standards changes, run the extractor |
| Modeling assistant | Claude Code running in a clone of the models repository, with the app's skills | Drafts edits, previews impact, opens draft pull requests after confirmation |
| AI reviewer | `claude` CLI in CI, no tools | Advises on rules that need judgment |
| CI | GitHub Actions plus a GitHub App | Runs the checks, labels, comments, logs decisions |
| App maintainer | Anyone with write access to the app repository | Changes the app by pull request; releases |

Roles come from the GitHub login via `config/people.yaml` (`login: da | project`). It is
read from `main`, never from the pull request, so a change cannot grant itself a role.

## 3. System context and repositories

```mermaid
flowchart LR
  subgraph Local["User's machine"]
    A["Claude Code + skills<br/>(.app/authoring)"]
    E["ERD editor<br/>127.0.0.1"]
    W["Clone of models repo<br/>models/ working tree"]
    A -- edits files --> W
    E -- edits files --> W
  end
  subgraph GH["GitHub"]
    M["models repo<br/>data-models-catalog"]
    P["app repo<br/>data-models-catalog-app"]
    CI["Actions: checks, AI review,<br/>routing, decisions, ERD preview"]
    PG["gh-pages<br/>pr/N/ previews"]
    DL["decision-log branch"]
  end
  A -- "gh: push, draft PR" --> M
  M -- "pull_request_target" --> CI
  CI -- "checks out app.pin sha" --> P
  CI --> PG
  CI --> DL
  M -- "scripts/bootstrap: app.pin" --> A
```

Two repositories, deliberately separate:

- **App repository** (`rdaudt-dm-poc/data-models-catalog-app`, this repo): ordinary software.
  Merging needs a pull request and the `tool-tests` check (ruleset `app-main`: pull request required,   `tool-tests` required, no deletion, no force push, no bypass, so even docs-only changes run the full suite); no DA approval. Tagged releases (`v0.9.0` is the latest).  

- **Models repository** (`rdaudt-dm-poc/data-models-catalog`): the models, workflows, rulesets,   `CODEOWNERS`, `app.pin`, `scripts/bootstrap`, `scripts/reload-demo` (section 4.7), the demo `seed/`  branches, and a thin `CLAUDE.md` that imports `.app/authoring/CLAUDE.md`.

Coupling is only `app.pin` (`repo`, `sha` as a full 40-hex id, optional `tag`). The tools find
their data with `tools/paths.py`: `APP_ROOT` is where the code is; `models_root()` is
`DMC_MODELS_ROOT`, else the git toplevel of the current directory, else `APP_ROOT`. Rules, schemas,
people and lineage are read from the app checkout, and models and git history from the models root.

## 4. Data model

### 4.1 Layout in the models repository

    models/<platform>/<Model>/
      model.yaml                  manifest
      <file-stem>.yaml            one object per file (table or view)
    lineage/lineage.json          dependency edges (in the app; extractor writes it)

For SQL Server a model is one database and the file stem is `{schema}.{name}`
(`Sales.Customer.yaml`), so same-named tables in different schemas coexist.

### 4.2 Object file (SQL Server)

Validated by `platforms/sqlserver/schema.json`. Required: `id`, `kind`, `description`,
`physical`, `owner`, `attributes`. Optional: `logical` (business name), `keys`, `indexes`,
`relationships`, `depends_on`, `sql` (for views).

- `kind`: table or view.
- `physical`: `service`, `database`, `schema`, `name`.
- Each attribute: `id`, `logical.name`, `description`, `physical.{name,type,nullable}`,
  `classification` is optional and no longer written: classification lives in the data catalog (`catalog/columns.json`).
- Relationships carry target, column pairs, cardinality, identifying flag.

### 4.3 Stable identity

Ids are `<platform>.<prefix>.<namespace parts>.<object>`, for example
`sqlserver.aw2019.sales.currency`, with attribute ids appended and relationships as
`<platform>.<prefix>.rel.<table>__<target>`. The `prefix` comes from `model.yaml`.
Ids are **not derived from physical names**, so a rename keeps its id and diffs track
identity, not text. Everything that compares two versions (`diff_classify`, `erd_data`,
impact) matches by id.

### 4.4 Manifest (`model.yaml`)

`platform` and `prefix` required; `subject_areas` maps an area name to object ids. Validated by `schema/manifest.schema.json`. Subject areas drive scoping in the ERD tools. `validate` refuses an area that lists an id which is not a table or view of the model, or lists one twice. An object may appear in several areas (hub tables are shared into the areas that refer to them).

### 4.5 Platforms

Each `platforms/<id>/` holds `platform.yaml` (`id`, `name`, `aliases`, `namespace`, `file_stem`), `schema.json` and `guidance.md`. `tools/platforms.py` loads them and offers `list`, `resolve TEXT` (used by the assistant to pick a platform from a person's words) and `guidance ID`. Rules can be limited to platforms (`T-01`, `T-02`: `sqlserver`).

### 4.6 Standards

`standards/rules.yaml` defines 15 rules, each with an enforcement mode and severity:

| Group | Rules (mode, severity) |
|---|---|
| Naming | N-01 tables, N-02 columns, N-03 primary key, N-05 abbreviations and reserved words (deterministic, blocking); N-04 foreign keys (both, blocking); N-06 logical names (AI, advisory) |
| Descriptions | D-01 present (deterministic, blocking); D-02 meaningful (AI, advisory) |
| Keys | K-01 primary key present, K-02 relationships complete (deterministic, blocking) |
| Types | T-01 deprecated types (deterministic, blocking, SQL Server); T-02 yes/no attributes (both, advisory, SQL Server) |
| Classification | none: personal data is reported from the data catalog as a warning (section 7.2) |
| Impact | I-01 breaking changes justified (both, blocking); I-02 dependent views updated (AI, blocking) |

`standards/exceptions.yaml` lists standing exceptions as `{rule, element, reason}` where `element` is a stable id and `*` is a wildcard. `standards/RULES.md` is generated (`python -m tools.rules_md`). 
Violations already on the base are never reported: only what a change introduces counts.

### 4.7 The demo data and its baseline

The models repository holds two extracted SQL Server models as the demo data: `AdventureWorks2019` (prefix `aw2019`, 91 objects: 71 tables and 20 views, in 13 subject areas) and `AdventureWorksDW2019` (prefix `awdw2019`, 35 objects: 30 tables and 5 views, in 11 areas).

- **Extractor** (`python -m tools.extract [SERVER] [--out DIR | --check]`): reads the catalog views   through `pyodbc` (Windows login, ODBC Driver 17, `requirements-extract.txt`, `ApplicationIntent=ReadOnly`),   reads all databases before it writes anything, and produces the model files, a `model.yaml` per model and `lineage/lineage.json`. `--check` writes nothing and reports what would change and how many
  foreign keys leave their subject area; `--out DIR` writes to a scratch folder. Extraction is Windows-only for now.
- **Inputs** in `tools/extract/`: `databases.yaml` (database to id prefix), `subject_areas.yaml` (each object's home area, plus `shared` hub objects also listed in other areas; objects not listed fall back to their schema, or `Warehouse` for `*DW2019`), `logical_names.yaml` (polished business names; the rest are generated from physical names) and `synthetic_lineage.json` (consumers and ETL past the views, flagged synthetic).
- **Data catalog** (the models repository's `catalog/`): `python -m tools.catalog_export [SERVER]` dumps the SQL Server data dictionary (names, types, descriptions; no classification) to `catalog/export.json`, and `python -m tools.catalog_tag` tags it into `catalog/columns.json` from DA overrides in `catalog/overrides.yaml`, then the name patterns of `standards/data-classification-patterns.yaml`, then the default (Internal). `tools/catalog.py` reads it; the checks read it from `main`, never from a pull request. The policy is `standards/data-classification-policy.md`; `tools/privacy.py` turns it into the Privacy section of the AI review comment, the `privacy:review` label and the check title count. Privacy results are warnings and never change the verdict.
- **Baseline**: the extracted models as merged, marked by an annotated tag `demo-baseline-<date>` in the models repository (latest `demo-baseline-2026-12-24`). The older `demo-baseline` tag holds an obsolete layout.
- **Reload**: `scripts/reload-demo.ps1|.sh` restores `models/` from the newest `demo-baseline-*` tag (or `--tag`). `--local` (default) commits the restore on a new `demo/reload-<date>` branch and pushes nothing; `--pr` branches from `origin/main`, pushes and opens a pull request that a DA decides with `/decision self-merge`. It refuses on a dirty tree, untracked files under `models/`, a missing tag, or a repository that is not the models repository, and is idempotent.
- **Seeds**: nine `seed/` branches (`s01`..`s07`, `s02-fix`, `s09`), each one commit on the baseline, give repeatable demo scenarios (`docs/demo-script.md`). They are cherry-picked onto a branch from `main`.
- `tests/fixtures/models/` is a separate, test-only sample (91 tables) and is not refreshed by the extractor.

## 5. Component catalog (app repository)

| Module | Role |
|---|---|
| `paths`, `yamlio`, `layout`, `platforms` | Locate files, load YAML safely (no code execution), map `{path: text}` to models, platform registry |
| `check_parse` | Load a base/head pair of file sets from git objects |
| `validate` | Schema and integrity check of **all** model files at a commit (so a delete or rename cannot orphan a reference). Backs the `model-schema` check |
| `checks`, `standards` | One function per deterministic rule, registered by rule id; reports new findings only; I-01 also reads the PR body and lineage |
| `diff_classify` | Classifies a change by id: added, object added, breaking kinds and so on |
| `impact` | Who is downstream: lineage edges, ETL column mappings, and (for views) column names found in SQL. Renders the impact report; tells justified from unjustified breaks |
| `review` | AI review: `prepare` builds the prompt, `extract` reads the model's stream, `finish` normalises, decides severity and verdict, and writes the check, comment and labels |
| `routing` | Labels (`origin:*`, `change:breaking|additive|other`) and DA reviewers to request |
| `decisions` | The `/decision` comment protocol, the decision log, bypass detection |
| `metrics` | Reads the decision log: how the AI review performed, by origin |
| `pin_review` | Explains what moving `app.pin` changes (compares app commits through the GitHub API) |
| `activity`, `session_status` | Read-only GitHub views for DAs (what happened lately) and for any session (branches, open PRs, CI state) |
| `preview` | Local pre-PR check: validation, rules, change classes, impact. Everything CI runs except the AI review |
| `extract` | Regenerates SQL Server models and lineage from a live server; run by a DA (section 4.7) |
| `lineage` | `LineageProvider` interface and `FileLineage`, which reads `lineage/lineage.json` |
| `migrate_layout` | One-time migration to the platform layout (history, `docs/releasing.md`) |
| `erd_*` | The ERD viewer and editor (section 10); `erd_since` finds the commit a co-design session compares against |

## 6. Life of a model change

```mermaid
sequenceDiagram
  participant U as Project team member
  participant A as Local AI assistant
  participant W as Local working tree
  participant G as GitHub (models repo)
  participant C as GitHub Actions (AI-powered)
  participant D as Data architect
  U->>A: 𝟭 𝗗𝗿𝗮𝗳𝘁: describes a need
  A->>W: edits models/ (skill model-change)
  A->>U: 𝟮 𝗣𝗿𝗲𝘃𝗶𝗲𝘄: shows design and impact (impact-preview, tools.preview)
  A->>W: 𝟯 𝗗𝗲𝘀𝗰𝗿𝗶𝗯𝗲: writes the PR body (pull_request_template.md)
  U->>A: 𝟰 𝗦𝘂𝗯𝗺𝗶𝘁: confirms
  A->>G: branch model/<topic>, push, draft PR (open-model-pr)
  G->>C: 𝟱 𝗔𝘂𝘁𝗼𝗺𝗮𝘁𝗲𝗱 𝗿𝗲𝘃𝗶𝗲𝘄: pull_request_target
  C-->>D: notification: PR opened or pushed
  C-->>G: model-schema, standards, ai-review, labels, impact comment, ERD preview
  C-->>D: notification: AI review verdict
  C-->>U: notification: AI review verdict
  D->>G: 𝟲 𝗗𝗲𝗰𝗶𝘀𝗶𝗼𝗻: approve / reject / /decision comment
  C-->>U: notification: DA review or comment
  G->>G: 𝟳 𝗠𝗲𝗿𝗴𝗲 𝗮𝗻𝗱 𝗹𝗼𝗴: merge (gated)
  C-->>U: notification: merged
  C-->>G: decision log line on decision-log branch
```

Each numbered step below is marked in the diagram: the first message of a step carries its number
and name in bold. Solid arrows
are actions; dashed arrows are automated results and notifications.

1. **Draft.** The project team member describes a need in business words. The `model-change` skill settles the
   platform, reads the rules and nearby models, asks one question at a time with a proposed default,  and edits `models/` only. It does not invent business meaning.
2. **Preview.** `python -m tools.preview` validates, runs the rules, classifies the change and
   renders impact. A change that fails `model-schema` is not ready; blocking findings may go forward  only if the project team member knowingly accepts that the PR cannot pass.
3. **Describe.** The PR body follows `pull_request_template.md`: summary, change classes, and a  `Justification:` line for anything dropped, renamed, narrowed or tightened that is used downstream (feeds I-01); `Closes #N` when it answers a request.
4. **Submit.** `open-model-pr` verifies identity (expected login equals the `gh` login and the
   remote URL's user; stops on any mismatch), moves work to `model/<topic>` from up-to-date
   `origin/main`, commits only the change's files, shows the project team member the change and impact, warns that submission publishes to the public repository, **asks for explicit confirmation**, rechecks identity, then pushes and opens a draft PR. It never reports success until the remote PR exists.
5. **Automated review** (section 7). Findings are advice; blocking findings keep the PR from passing.
   In the demo, Telegram messages (the dashed arrows, section 7.4) tell each side when to act.
6. **Decision.** A data architect (DA) other than the author approves, rejects, or records a `/decision`.
7. **Merge and log.** Every merged or closed PR adds a line to `decisions.jsonl` on `decision-log`.

## 7. Continuous integration (models repository)

All workflows run on `pull_request_target` (or `issue_comment`) so that secrets are available and the **trusted copy on `main`** runs. None executes code from the pull request.

| Workflow | Trigger | Does |
|---|---|---|
| `model-schema` | PR to main | `tools.validate` on the PR head. Required check; no bypass |
| `standards` | PR to main | `tools.standards` base→head, deterministic rules, posts a check. Required |
| `review` | PR to main (an edit that changes neither the description nor the base is ignored) | Job `impact` writes the impact comment. Job `prepare` builds the prompt and runs the duplicate search, with no secrets. Job `ai` runs the model. Job `publish` (holds the App key, never calls the model) writes the `ai-review` check, the comment and labels. Required check |
| `pr-routing` | PR to main | Applies labels and requests DA reviewers |
| `decisions` | PR to main | Records merged or closed PRs on `decision-log`; opens an issue for an unexplained bypass merge |
| `decision-reply` | `issue_comment` | Answers `/decision` comments; comment text is read through the API, never a shell |
| `pin-review` | PR touching `app.pin` | Comments what the new app commits change, listing files that alter rules, checks or who decides first |
| `erd-preview` | PR opened, synchronized, reopened, closed | Builds the ERD page for the PR, publishes under `gh-pages` at `pr/<n>/`, comments a link; cleans up on close; no preview for forks |
| `repo-tests` | PR touching `.github`, `app.pin`, `scripts`, `tests`, `CLAUDE.md`, `.gitignore` | The models repository's own tests (including `reload-demo`); read-only token, no secrets |
| `notify-pr`, `notify-review` | PR, review, comment and check events | Demo only: Telegram messages to the DA and team inboxes. They change nothing about who reviews or merges (`docs/demo-notifications.md`) |

### 7.1 How a workflow gets the app

Every job reads `app.pin` **from `main`**, validates `repo` as `owner/name` and `sha` as 40 hex
characters, checks out that commit into `.app/`, installs `.app/requirements.txt`, sets
`PYTHONPATH=.app` and `PYTHONSAFEPATH=1`, and asserts that `tools` imports from `.app`. The PR's own tree is data to read, never code to run.

### 7.2 The AI review

- Prompt built by `tools.review prepare`: rule catalog (AI and both-mode rules), exceptions, platform guidance, PR description, diff classification, impact report, validator findings, before and after text of each changed file and, when the change adds columns, the data classification policy and the new columns with their name-pattern matches and the most similar catalogued columns. Every line that came from the PR is numbered so it cannot pass as an instruction.
- Run: `claude --print --bare --model claude-opus-5-5 --effort medium --max-budget-usd 1 --tools ""
  --strict-mcp-config --disable-slash-commands --no-session-persistence` from an empty directory,
  with a JSON schema for the output (`findings[]`, `observations[]`). `read_stream` rejects any run whose init message shows tools or MCP servers.
- Output is data. `finish` keeps only findings whose rule is in the catalog (others become
  observations), clamps file and line, and **sets severity and verdict itself** from `rules.yaml`.
  Verdict is `recommended` or `not_recommended`; no verdict (model failed, timeout, bad output) is a **failed** `ai-review` check, never a silent pass.
- Re-runs reuse the previous comment (matched by an HTML marker) so it is edited, not duplicated.

### 7.3 Labels and reviewers

`routing.route` computes `origin:da|project` from the author's role, and `change:breaking`,
`change:additive` or `change:other` from `diff_classify` (only when the files validate). It removes stale managed labels and asks the DAs other than the author to review (logins, because the App cannot request a team).

### 7.4 Demo notifications through Telegram

For the demo on one workstation only: the project team member and the DA hear about each step of a
pull request in Telegram, so the two roles can be shown side by side. Full description and setup:
`docs/demo-notifications.md`. It changes nothing about who reviews, approves or merges, and it is not part
of the normal workflow.

**Workflows** (models repository, both run with `permissions: {}` and only send a message):

- `notify-pr` (`pull_request_target` to `main`: opened, synchronize, closed). Pull requests opened by `rdaudt`
  send nothing. Opened, new commits, or closed without merging go to the **DA inbox**; merged goes to the
  **Member inbox**.
- `notify-review` (`check_run`, `pull_request_review`, `issue_comment`). Three jobs: `ai` (the AI review
  passed or found the change not compliant: both inboxes), `da` (a review or comment by `rdaudt` on someone
  else's pull request: Member inbox) and `team` (a review or comment by anyone else: DA inbox).
  `/decision` comments and bot comments are not sent.

| When | Sent to |
|---|---|
| The team member opens a pull request, pushes new commits, comments or reviews, or closes without merging | DA inbox |
| The AI review passes (waiting for the DA) or finds the change not compliant | DA inbox and Member inbox |
| The DA approves, requests changes, reviews or comments | Member inbox |
| The DA merges | Member inbox |

**Nobody types in Telegram.** It only shows messages and links. To catch up on what happened while away,
the DA asks the assistant (skill `recent-activity`, backed by `tools.activity`), which reads GitHub itself,
by default since the DA's last look. This is why there are no bot commands, webhooks or polling.

**Set up once** (the messages are sent by a bot you create; the models repository needs three secrets):

1. In Telegram, send `/newbot` to BotFather and copy the token. Use a bot made only for this demo: a bot
   another program already reads (such as the Claude Code Telegram plugin) would compete for its updates.
2. Create two groups, **DA inbox** and **Member inbox**, add the bot to both, and send
   `/start@<bot username>` in each.
3. Get the two chat IDs (group ids are negative numbers):
   `(Invoke-RestMethod "https://api.telegram.org/bot<TOKEN>/getUpdates").result.message.chat | Select-Object title, id -Unique`
4. As `rdaudt`, store the secrets in the models repository; each command asks for the value:
   `gh secret set TELEGRAM_BOT_TOKEN`, `gh secret set CHAT_DA`, `gh secret set CHAT_MEMBER`
   (each with `-R rdaudt-dm-poc/data-models-catalog`).
5. Optional: open each group in its own Telegram Desktop window beside the matching role's window.

**If no message arrives:** open the Actions tab and read the `notify-pr` or `notify-review` run; a failed
send shows Telegram's error. If `notify-pr` never runs, the organization's Actions event policy may be
blocking `pull_request_target` (`docs/foundations-results.md`).

## 8. Governance

### 8.1 Repository rules (models repository)

| Ruleset | Applies to | Rule |
|---|---|---|
| `model-integrity` | default branch | PR required (0 approvals); `model-schema` must pass; no deletion or force push; **no bypass** |
| `review-gate` | default branch | 1 approving review, code owner required, stale reviews dismissed on push, last push approved by someone else; `standards` and `ai-review` required and up to date. Bypass: the DA team, **pull request mode only** |
| `log-writers` | `decision-log` | Only the GitHub App may create or update |
| `log-history` | `decision-log` | No deletion, no force push; no bypass |

`CODEOWNERS` is `* @rdaudt-dm-poc/data-architects`. In effect: `model-schema` can never be bypassed; `standards`, `ai-review` and the approval can be bypassed only by a DA through a pull request, and that bypass is recorded.

### 8.2 Decisions and the log

A DA comments on the PR:

    /decision approve-with-exceptions
    F1: reject - reason
    F2: defer - #41
    reason: ...

Decisions are `approve`, `approve-with-exceptions`, `reject`, `self-merge`; a rejection may add `missed: <rule> <file>:<line> - ...` and `misread: F2 - ...`. `decisions.merge_kind` calls a merge **normal** when a DA other than the author approved the exact head commit and all required checks passed, otherwise **bypass**. `record` writes one JSON line per merged or closed PR (verdict of the merged commit only, decisions, change classes, impact, models) to `decision-log`. A bypass merge with no explanation opens an issue. `tools.metrics` turns the log into per-origin accuracy of the AI review (missed, misread).

### 8.3 Changing the app and the enforced behaviour

App changes merge freely. They take effect in the models repository only when a DA approves a PR that changes `app.pin`. `pin-review` explains such a move. Changes to `standards/`, `schema/`, `platforms/`, `lineage/` or `config/people.yaml` change what is enforced or who decides, and must say so in the app PR. Steps: `docs/releasing.md` (merge, tag, note the full sha, open a pin PR changing only `app.pin`).

## 9. Authoring layer

`authoring/` ships to the models repository through the pin.

- `CLAUDE.md` (imported by the models repository's own `CLAUDE.md`): plain-words behaviour for
  non-experts, handle git and YAML for them, agree design before editing, confirm before publishing, use only the current user's authenticated identity, never approve or merge, never post a `/decision`  without a DA's confirmation, edit nothing outside `models/` unless a DA asked.
- `skills/`: `start-session`, `model-change`, `erd-editor`, `impact-preview`, `model-review` (predicts the CI review, after a commit), `open-model-pr`, `co-design` (a DA opens a pull request in the editor, and saves a session back to its branch), and for DAs `recent-activity` and `da-decision`.
- `scripts/bootstrap(.ps1|.sh)` in the models repository checks out the app at the pin into `.app/`, creates `.venv` and installs the skills. Run again after each pin move; tools warn when `.app/` is not at the pinned commit.
- `start-session` runs `tools.session_status` (JSON, read-only, never raises, exit 0) to sync, list open PRs and CI state, and suggest cleanup.

## 10. ERD tooling

### 10.1 Shared data path

`erd_data.build_diagram` turns `{path: text}` file sets (base and head) into one diagram per model.
Objects are matched by id; the head side wins for content and the base side supplies what the head lacks, so removed items remain as `removed` ghosts. Missing relationship targets become **stubs** (shown dashed, not counted). `erd_scope` chooses which objects load: table-name globs (`schema.name`, case-insensitive), subject areas, or the whole model, expanded by a neighbour depth of 0 to 3.
Limits count loaded tables: ≤150 loads; 151–1,500 needs consent; >1,500 refused; >100 draws names only. `erd_html` renders a single self-contained page (embedded JSON, all names drawn as text, never markup). Assets are under `tools/erd_assets/`.

### 10.2 Viewer (phase 1, read-only)

`python -m tools.erd_html` either browses the working tree or, given `BASE HEAD`, renders a PR
preview with the change drawn on the diagram. It never blocks a PR. The `erd-preview` workflow runs the PR mode in an untrusted build job and a separate publish job that only copies `comment.md` and `index.html` (size-limited, marker line checked) to `gh-pages`.

### 10.3 Editor (phase 2, local)

A single-user local web app: `python -m tools.erd_editor`. **It edits the model files in the working tree and does nothing else**: no git writes, no network except `127.0.0.1`.

```mermaid
flowchart TB
  B["Browser page<br/>(erd_assets JS)"] -- "HTTP JSON + SSE" --> S["erd_server<br/>ThreadingHTTPServer"]
  S --> N["erd_session.Session"]
  N --> X["erd_edit.apply_edit<br/>(pure)"]
  N --> V["validate.model_errors"]
  N --> D["erd_data / erd_scope"]
  N <--> F[("models/ files")]
  N <--> L[(".git/erd-layout.json")]
  N -- "read-only git" --> G[("git objects: base")]
```

**Server** (`erd_server.py`): binds `127.0.0.1`. Routes:

| Route | Method | Purpose |
|---|---|---|
| `/` | GET | The page |
| `/api/models` | GET | Models with table counts |
| `/api/scope` | POST | Choose or change what is loaded |
| `/api/diagram` | GET | Current diagram (with marks against the base) |
| `/api/table` | GET | One table's full detail for the form |
| `/api/edit` | POST | One edit operation (validated, written, answer is the new state) |
| `/api/layout` | GET, PUT | Table positions |
| `/api/events` | GET | Server-sent events; the server polls the files once a second and signals changes |

**Session** (`erd_session.Session`): holds the file set, the scope, the base and a digest. It reads
git only to find the base (fork point from `origin/main`, else `main`) and where to keep layout. An edit is: `apply_edit` (pure; returns only the paths that change, text or `None` for delete) →
`validate.model_errors` on the would-be file set → snapshot the touched files → write → on any failure restore the snapshot. An edit that would make the model fail its structure checks is refused, not written.

**Edit operations** (`erd_edit`): table fields, add/delete/rename/retype columns, primary key
membership, relationships (add, change, retarget, delete), add table (optionally into a subject area,
which also edits `model.yaml`), delete table (refused while referenced), and raw whole-file YAML.
File names are checked for cross-platform safety (reserved characters, Windows device names, dots and spaces, length, and case-only collisions).

**Behaviour contracts:**

- Form edits save about 0.4 s after typing stops; "Show YAML" saves on leaving the box.
- Files changed outside the editor are noticed within about a second; a conflicting unsaved field keeps the user's value and says so. A broken file on disk shows a Problem banner and keeps the last valid diagram.
- Marks (`+`, `~`, `-`, breaking sign) are against the base and cover structural changes only; a
  description-only edit is not marked.
- Rewriting a file uses the repository's standard YAML style and **drops comments**; line endings are kept.
- Positions are per user and per clone in `git rev-parse --git-path erd-layout.json`, never tracked; outside a git clone they live in memory only.
- Handoff: the panel lists changed files and a ready sentence to give the assistant, which then runs
  `model-change`, `impact-preview` and `open-model-pr`.

**Co-design** (v0.8.0, `docs/co-design.md`): a DA and a team member work one proposal in a live session.
`python -m tools.erd_editor --model <Model> [--since REF]` additionally marks what changed *since* a reference commit (by default the newest commit by the current user after the fork point, found by `erd_since.find_since`; an unknown ref exits with code 2): changed, added and removed objects, including your own unsaved edits, and removed items drawn as ghosts. The payload carries `since_files`, and the Save box lists the files to commit. Saving is a git step done by the assistant (skill `co-design`): it commits locally before it rebases, then pushes to the pull request branch. The editor itself still writes no git.

**Security of the local server:** `Host` must be `127.0.0.1:<port>` or `localhost:<port>` (DNS rebinding); a request with `Origin` must match the page; a cross-site request is refused (403) except a top-level navigation to the page; writes must be `application/json` ≤ 1 MiB; no framing (`X-Frame-Options: DENY`, `frame-ancestors 'none'`); `Cross-Origin-Opener-Policy: same-origin`.

## 11. Trust boundaries and security model

| Boundary | Control |
|---|---|
| PR content → CI | `pull_request_target` runs `main`'s workflow; the app is the pinned commit; PR files are parsed with a safe loader, never executed; fork PRs get no secrets-bearing jobs (`head.repo.full_name == github.repository`) |
| PR content → AI | Numbered text only; no tools, no MCP, no slash commands, no session persistence, budget cap; output validated against a schema and a rule catalog; severity and verdict computed outside the model |
| Secrets | Model key only in the `ai` job (which has no App key); App key only in jobs that never call the model; `publish` in a protected `trusted` environment |
| Who decides | Role from `people.yaml` on `main`; approval by a DA who is not the author on the exact head commit; ruleset bypass only through a PR and recorded |
| Assistant actions | Identity verified before remote writes; explicit confirmation before publishing; never approve, merge or push to `main` |
| Decision log | Writable only by the App; history cannot be rewritten |
| Local editor | 127.0.0.1 only; Host/Origin/content-type rules; no git writes |

## 12. Testing and quality

- App: `pytest` (901 tests at v0.9.0) with `tests/fixtures/models/` (91-table AdventureWorks sample) and   `tests/gitutil.py` for temporary repositories. The extractor is tested with a faked catalog (no SQL Server needed). Test files cover every tool module; ERD page logic runs under Node with a small DOM stub (a missing `node` skips locally, fails in CI). Required check: `tool-tests`.
- Models repository: `repo-tests` for its scripts and workflow files (148 tests, including `reload-demo`).
- Not automated: the ERD page in a real browser (DOM, typing, drag). A manual run on 2026-12-14 found no failures in the flows listed in `docs/superpowers/ERD-EDITOR-WHATS-NEXT.md`; the narrow-window layout remains unchecked.

## 13. Known limits

- Platforms: SQL Server only. A second platform needs `platforms/<id>/`, an extractor, and rules limited by `platforms`.
- `lineage` comes from a file; the `LineageProvider` interface exists for a catalog-backed source. Past the views, consumers and ETL are synthetic and flagged so (5 of 102 edges at the last extraction).
- Extraction runs on Windows only (Windows login through ODBC Driver 17). Columns are not classified by it: classification comes from the data catalog, which is a one-time export and can be out of date.
- A docs-only change in the app repository still runs the whole `tool-tests` suite (parked idea to skip it).
- Editor: about 1.5 s per edit on 91 tables (whole model reloaded each time); no retry after a failed
  edit; duplicate column names are caught in exact case only; slow-connection and YAML-bomb hardening not done; a failed rollback can leave files half changed (documented, check `git status`). The full list is in `docs/superpowers/ERD-EDITOR-WHATS-NEXT.md`.
- Comments in model files are lost when the editor rewrites a file.
- A models folder nested in another git repository keeps its layout in the parent's `.git`.

## 14. Planned and parked

### 14.1 AI chat panel in the ERD editor (parked 2026-12-14, no approved design)

*Idea (the user's):* the user states a requirement in a chat panel, the AI recommends a model change, the editor shows it on the diagram, and after approval the AI submits a draft PR, as in Claude Code today.

*Facts found:*

- Reusable: validated and rolled-back `/api/edit`, file polling and redraw, SSE, the existing skills.
- Missing: a "proposed" state. The editor writes live; rejecting an AI change would otherwise mean
  reverting real files, risky next to the user's own unsaved work.
- Conflict: submitting needs git writes and a push, which the editor promises never to do.
- No authentication beyond Host/Origin: a chat that can push needs a per-session token.
- Needs the Claude CLI and credentials on each machine. `review.py` runs the CLI with **no** tools, so a chat with tools is a different, riskier mode.

*Approaches:* A, a full agent in the panel (closest to Claude Code, weakest boundaries, hard to preview); B, structured proposals (the AI returns edits in the `/api/edit` vocabulary, applied to an in-memory copy, drawn with distinct marks, accepted through the same validated path, submit as a separate confirmed step reusing `open-model-pr`); C, a thin front for a real Claude Code session (least work, no preview before approval). Leaning B. The "never runs git write" promise would change to "only after the user confirms Submit, with the identity check".

### 14.2 Other parked items

Editor speed (memoise `yamlio.load`), retry after a failed edit, hardening items, and housekeeping are listed in `docs/superpowers/ERD-EDITOR-WHATS-NEXT.md` (untracked by choice).

## 15. Glossary

| Term | Meaning |
|---|---|
| DA | Data architect: a person who may approve model changes |
| Pin | `app.pin` in the models repository: the app commit CI runs |
| Bypass | A merge by a DA without the normal approval or required checks; always recorded, explained or flagged |
| Stub | A table referenced by a loaded table but not loaded; drawn dashed, read-only |
| Base | The commit the editor and viewer compare against (fork point from `origin/main`) |
| Scope | Which tables of a model the ERD page loads |
| Stable id | The id of an object or attribute that survives renames |
