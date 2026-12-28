# Data models catalog: FAQ

How the solution works, what is AI and what is not, what happens to a data model change,
and what a data architect (DA) can do with it.

Based on app `v0.12.0` and the models repository's workflows and rulesets as committed.
Where this page and the code disagree, the code is right. Rules are defined only in
`standards/rules.yaml`; the summaries here are for reading.

## Contents

1. [The basics](#1-the-basics)
2. [AI and deterministic workflows](#2-ai-and-deterministic-workflows)
3. [Drafting a change](#3-drafting-a-change)
4. [What happens on a pull request, step by step](#4-what-happens-on-a-pull-request-step-by-step)
5. [The modeling rules](#5-the-modeling-rules)
6. [Reading the CI messages (for DAs)](#6-reading-the-ci-messages-for-das)
7. [Duplicate entities](#7-duplicate-entities)
8. [Impact and breaking changes](#8-impact-and-breaking-changes)
9. [What a DA can do with a submission](#9-what-a-da-can-do-with-a-submission)
10. [Approved, rejected, closed](#10-approved-rejected-closed)
11. [Bypassing the rules](#11-bypassing-the-rules)
12. [The decision log and metrics](#12-the-decision-log-and-metrics)
13. [Security and trust](#13-security-and-trust)
14. [ERD diagrams and co-design](#14-erd-diagrams-and-co-design)
15. [Changing the rules and the app](#15-changing-the-rules-and-the-app)
16. [Troubleshooting](#16-troubleshooting)
17. [Limits](#17-limits)
18. [Glossary](#18-glossary)

---

## 1. The basics

### What is this?

A way to keep data models as files in git. A model change is a pull request (PR): drafted
with help, checked automatically, reviewed by an AI that only advises, and decided by a
human data architect.

### What problem does it solve?

Model changes get a consistent standard, a visible impact on downstream consumers, a
recorded decision and a full history, without relying on a reviewer to remember every rule.

### What are the guiding principles?

- **Models are code.** One YAML file per table or view, reviewed in a PR.
- **Checks advise, a person decides.** Only a DA approves. No AI approves or merges.
- **One definition of a rule.** `standards/rules.yaml`.
- **The enforcing code is pinned.** Changing what is enforced is itself reviewed.
- **PR content is data.** It is never executed.

### Does it change any database?

No. It does not deploy DDL, hold data, or act as a live metadata catalog. Merging a PR
changes the *model*, not a database.

### Which platforms are supported?

SQL Server only, today. The core is platform-neutral; each platform adds a folder under
`platforms/` (see `adding-a-platform.md`).

### Who is involved?

| Actor | What they do |
|---|---|
| Project team member | Describes a need, agrees a design, confirms submission |
| Data architect (DA) | Reviews, decides, merges, moves the app pin, approves rule changes |
| Modeling assistant | Claude Code on your machine, with the app's skills |
| AI reviewer | The `claude` CLI in CI, with no tools |
| CI | GitHub Actions plus a GitHub App that reports the checks |
| App maintainer | Changes the tools by PR in the app repository |

### How does the system know whether I am a DA?

From `config/project.yaml` in the models repository, under `people:` (`da` or `project`),
read from `main` and never from the PR. So a PR cannot grant its own author a role. The DA
also belongs to the GitHub team that owns the repository (`CODEOWNERS`).

### Why are there two repositories?

| Repository | Holds | Merging needs |
|---|---|---|
| App (`data-models-catalog-app`) | Tools, rules, platforms, skills, lineage | A PR and the `tool-tests` check |
| Models (`data-models-catalog`) | Models, workflows, rulesets, `config/project.yaml`, `app.pin` | The full review gate |

The models repository runs the app at the exact commit `app.pin` names. An app change has
no effect until a DA approves a PR that moves the pin.

### Where do the models live?

    models/<platform>/<Model>/
      model.yaml                  platform, prefix, subject areas
      <schema>.<name>.yaml        one table or view

### What are stable ids and why do they matter?

Every object, column and relationship has an id such as
`sqlserver.aw2019.sales.currency`. It does not come from the physical name, so a rename
keeps its id and is seen as a rename. **If you change the id, the system sees a drop plus
an add.**

---

## 2. AI and deterministic workflows

### Where exactly is AI used?

In two places:

1. **On your machine:** the modeling assistant (Claude Code with the app's skills).
2. **In CI:** one job, `ai`, inside the `review` workflow.

Everything else is ordinary code.

### The full map

| Activity | Where | Kind |
|---|---|---|
| Turning a business need into a design | Local | **AI** |
| Editing model files on request | Local | **AI** (or you, by hand) |
| `model-review` skill (predicts the CI review) | Local | **AI** |
| Explaining impact, findings, status, activity | Local | **AI** over deterministic output |
| Drafting a `/decision` comment | Local | **AI** drafts, the DA confirms |
| Similar-table search (`tools.similar`) | Local and CI | Embedding model (machine learning, not an LLM) |
| `tools.preview` (validate, rules, impact) | Local | Deterministic |
| ERD viewer and editor | Local | Deterministic |
| `model-schema` check | CI | Deterministic |
| `standards` check | CI | Deterministic |
| Impact report | CI | Deterministic |
| Building the review prompt | CI | Deterministic, plus the embedding search |
| **The review itself** (`ai` job) | CI | **AI** |
| Severity and verdict | CI | Deterministic |
| Duplicate verdict | CI | AI compares, code decides |
| Labels, reviewers, ready-for-review | CI | Deterministic |
| `/decision` parsing, decision log, bypass detection | CI | Deterministic |
| Pin review, ERD preview, notifications | CI | Deterministic |

### Which LLM does the CI review use, and where is it set?

As command-line flags in the models repository's `.github/workflows/review.yml`:

    --model claude-opus-5-5 --effort medium --max-budget-usd 1

The CLI version is pinned in the same file, and the key is the `ANTHROPIC_API_KEY` secret.
Changing the model is a PR in the models repository; moving `app.pin` does not do it.

### Which LLM does my local assistant use?

Whatever your own Claude Code is set to. The project does not pin it, so two people may get
different drafts.

### What does a CI review cost?

In the recorded test runs, $0.04 to $0.10 per review, with a cap of $1 per run.

### Can the AI approve or merge?

No. It produces findings. The `ai-review` check passes or fails, and a DA still has to
approve.

### Is the AI the one that decides "Recommended"?

No. The model returns findings, observations and table comparisons. Code then:

- drops findings that cite a rule not in the catalog (they become observations),
- takes each severity from `rules.yaml`,
- adds the deterministic findings,
- says **Not recommended** if any blocking finding remains, else **Recommended**.

### What can the CI model see and do?

It sees a prompt: the rule catalog, standing exceptions, platform guidance, PR description,
change classification, impact report, validator findings, the before and after of each
changed model file, and similar tables. It has **no tools**: no shell, no network, no files.
A run that reports any tool or MCP server is rejected.

### Is the AI review repeatable?

No. It can differ between runs and it can miss things. The deterministic checks are
repeatable.

### What still works if the AI is down?

Validation, standards, impact, labels, ERD preview and decisions. But `ai-review` is a
required check, so it fails, and a DA must merge through the bypass with a decision.

---

## 3. Drafting a change

### What do I need?

git, Python 3.12, a clone of the models repository, and for the assistant path the GitHub
CLI and Claude Code. Run `scripts/bootstrap` once, and again whenever `app.pin` changes.

### How do I set up my machine?

| What you need | Team member | DA |
|---|---|---|
| git, with your own `user.name` and `user.email` | Yes | Yes |
| Python 3.12 (`python` on your path) | Yes | Yes |
| GitHub CLI, signed in as yourself (`gh auth login`) | With the assistant; otherwise optional | Same |
| Claude Code, signed in | Assistant path only | Assistant path only |
| Write access to the models repository (PRs from forks get no checks) | Yes | Yes |
| Listed under `people:` in `config/project.yaml` | As `project` | As `da` |
| Member of the `data-architects` team | No | Yes |

Then, once per clone:

    git clone https://github.com/<org>/<models-repo>.git
    cd <models-repo>
    scripts\bootstrap.ps1        # Windows
    scripts/bootstrap.sh         # macOS and Linux
    claude                       # assistant path

`bootstrap` checks out the app under `.app/` at the pinned commit, creates `.venv`, installs
the requirements (including the similar-table search, with a CPU build of PyTorch) and copies
the skills into `.claude/skills`. Run it again whenever `app.pin` changes, then restart
`claude`. Never edit anything under `.app/`.

To check it worked, say "Start a session".

You do not need the app repository clone, or your own API key for the CI review (the
repository holds that). On macOS and Linux the interpreter is `.venv/bin/python` wherever
this page shows `.venv/Scripts/python`.

A DA who refreshes the demo models from SQL Server also needs Windows, ODBC Driver 17 and
`requirements-extract.txt` (see `releasing.md`).

### How do I propose a change with the assistant?

Run `claude` in your clone and say what you need in business words, for example "we need to
record which promotion code a customer used on an order". The assistant:

1. finds the platform,
2. reads the rules and nearby tables, and searches for similar ones,
3. asks one question at a time (what does one row mean, what identifies it, what it
   connects to, which columns are personal data),
4. shows the design and **waits for your agreement**,
5. edits the files on a `model/<topic>` branch,
6. previews the findings and impact,
7. asks for **explicit confirmation** before publishing, then opens a draft PR.

### Will the assistant make sure my requirements are met?

The local AI modeling assistant helps draft a data model change aimed at the needs you
describe, within the modeling standards; you and the data architect confirm that it actually
meets them.

It is instructed to ask about gaps, not invent business meaning and get your agreement on
the design before editing, but nothing checks the result against your requirements, and no
record of requirements is kept (traceability is not implemented).

### What will the assistant refuse to do?

Approve or merge, push to `main`, edit outside `models/` unless a DA asked in that session,
switch GitHub accounts, post a `/decision` without a DA's confirmation, or invent business
meaning.

### What skills are available, and how do I invoke them?

Run `claude` in your clone of the models repository, then say what you need in plain words
or type the skill's name as a slash command, such as `/start-session`.

| Skill | Who | What it does | Example phrase |
|---|---|---|---|
| `/start-session` | Both | Syncs `main`, shows open requests and offers cleanup; DAs also see what awaits them | "Start a session" |
| `/model-change` | Both | Turns a need into a design, and edits the model once you agree | "We need to record the promo code on an order" |
| `/erd-editor` | Both | Opens the diagram editor | "Show me the Sales model on a diagram" |
| `/impact-preview` | Both | Shows who a change affects | "Who is affected?" |
| `/model-review` | Both | Predicts the CI AI review; needs a commit | "Review it like the AI will" |
| `/open-model-pr` | Both | Submits a draft PR, or reports a request's status | "Send this for review" |
| `/co-design` | Both | Works on an existing PR in the editor | "Open request 12 in the editor" |
| `/recent-activity` | DA | Catches you up on pull requests | "Catch me up" |
| `/da-decision` | DA | Drafts a `/decision` comment and posts it after you confirm | "Record my decision on #12" |

`scripts/bootstrap` (`.ps1` or `.sh`) copies the skills into the clone's `.claude/skills`.
Run it again whenever `app.pin` changes, then restart `claude`. `/decision` is not a skill:
it is a comment on the PR, which `/da-decision` helps you write.

A team member typically goes `model-change`, `impact-preview`, `model-review`, then
`open-model-pr`.

### Can I do it without AI?

Yes. Branch, edit the YAML, run `.venv/Scripts/python -m tools.preview`, commit, push, open
a draft PR. See `user-guide-team.md`. The CI checks, AI review included, still run.

### What does `tools.preview` cover?

Validation, deterministic rules, change classes and impact, on your working files compared
with `origin/main`. It does **not** run the AI review or the duplicate search.

### What goes in the PR description?

- **Summary:** what changes and why, in business terms.
- **Change classes:** `breaking`, `additive` or `other`.
- `Justification: <reason>` for anything dropped, renamed, narrowed or tightened that
  something downstream uses.
- `Justification: <NewTableName> <reason>` for a new table that repeats a concept.
- `Closes #<n>` if it answers a request.

---

## 4. What happens on a pull request, step by step

    draft PR opened
       |
       +-- model-schema ......... are the files valid?            (required)
       +-- standards ............ scripted rules                  (required)
       +-- review
       |     +-- impact ......... who is downstream (comment)
       |     +-- prepare ........ builds prompt, finds similar tables
       |     +-- ai ............. the model reviews
       |     +-- publish ........ ai-review check, comment, labels (required)
       +-- pr-routing ........... origin and change labels
       +-- erd-preview .......... diagram of the change (link)
       +-- pin-review ........... only when app.pin changes
       |
    AI passes -> draft marked ready, DA asked to review
    AI fails  -> stays draft; after 3 failures, needs-da-help
       |
    DA decides -> merge or close -> one line in the decision log

### Step 1. You open a draft PR into `main`

Only PRs into `main` run the checks.

### Step 2. CI loads trusted code

Each job reads `app.pin` **from `main`** and checks out that app commit. It runs `main`'s
workflow and rules. Your PR's files are read as data and never executed.

### Step 3. `model-schema`

Validates **all** model files (not only changed ones) against the platform schema, checks
ids, prefixes, subject areas and references. A delete cannot leave a dangling reference.
**Nobody can bypass this check.**

### Step 4. `standards`

Runs the scripted rules. Only violations your change *introduces* count; problems already on
`main` are not reported. Fails on any blocking finding.

### Step 5. Impact report

A comment listing each change, its rating and what is downstream (section 8).

### Step 6. AI review

- `prepare` builds the prompt and runs the duplicate search, with no secrets.
- `ai` calls the model, holding the key but unable to write anything.
- `publish` turns the output into the `ai-review` check and the comment, never calling the
  model.

### Step 7. Routing

Labels `origin:project` or `origin:da`, and `change:breaking`, `change:additive` (a PR can
have both) or `change:other`.

### Step 8. ERD preview

A link to an interactive diagram with the changes marked.

### Step 9. Ready or not

| AI result | What happens |
|---|---|
| Recommended | Label `ai-recommends-approval`; draft marked ready; DAs asked to review |
| Not recommended or no verdict | Stays draft; fix and push |
| Third failure | Label `needs-da-help`; DAs asked to review |

Do not click "Ready for review" yourself.

### Step 10. You fix and push

Checks rerun on the new commit. The AI comment is edited in place. A push dismisses earlier
approvals. Editing the description reruns `standards` and the AI review; editing only the
title does not rerun the review.

### Step 11. DA decides

See section 9.

### Step 12. Merge or close, then log

One line is written to `decisions.jsonl` on the `decision-log` branch.

### What if the PR touches no model file?

`ai-review` passes with "No model changes". That is **not** a recommendation: the PR is not
marked ready or labelled.

### What about PRs from a fork?

The check jobs are skipped, so the required checks are never reported and no preview is
built. Branch in the repository itself.

---

## 5. The modeling rules

### What are they?

| Rule | Topic | Checked by | Severity |
|---|---|---|---|
| N-01 | Table names: PascalCase singular nouns | Script | Blocking |
| N-02 | Column names: PascalCase, letters and digits | Script | Blocking |
| N-03 | Single-column key named `<TableName>ID` (`Header` dropped) | Script | Blocking |
| N-04 | Foreign key names match the referenced key, optional role prefix | Script + AI | Blocking |
| N-05 | No unapproved abbreviations or reserved words | Script | Blocking |
| N-06 | Logical names are business terms | AI | Advisory |
| D-01 | Descriptions present | Script | Blocking |
| D-02 | Descriptions meaningful | AI | Advisory |
| K-01 | Every table has a primary key | Script | Blocking |
| K-02 | Relationship columns exist with matching types | Script | Blocking |
| T-01 | No `text`, `ntext`, `image` (SQL Server) | Script | Blocking |
| T-02 | Yes/no columns are `bit` and end in `Flag` (SQL Server) | Script + AI | Advisory |
| C-01 | Personal information classified `pii` | Script + AI | Blocking |
| I-01 | Breaking changes with consumers are justified | Script + AI | Blocking |
| I-02 | Dependent views updated or listed as accepted breakage | AI | Blocking |
| M-01 | No duplicate concepts | AI compares, code decides | Blocking |

### Blocking or advisory: what is the difference?

A **blocking** finding fails its check. An **advisory** one is shown and does not.

### Why did a rule not fire on something obviously wrong already in the model?

Only new violations are reported. Renaming one bad name to another bad name counts as new.

### Are the scripted checks complete?

No. N-05 recognises only the listed abbreviations. C-01's script matches a list of column
names (`FirstName`, `EmailAddress`, `BirthDate` and so on, including names ending in them);
subtler cases are left to the AI. N-01 detects plurals by the word ending.

### Can there be exceptions?

Yes. `standards/exceptions.yaml` holds standing exceptions (`rule`, `element`, `reason`,
with `*` wildcards). Today: `*.rowguid` for N-02, and `Person`'s shared key for N-03. Adding
one is an app PR plus a pin move.

---

## 6. Reading the CI messages (for DAs)

### In what order should I read them?

1. **Labels** and author: who sent it, is it breaking?
2. **`model-schema`**: if red, stop. Nothing else is meaningful.
3. **`standards`**: which scripted rules are broken.
4. **Impact report**: who gets hurt.
5. **AI review comment**: findings, observations, similar tables.
6. **ERD preview**: the shape of the change.
7. **PR description**: are the justifications real?

### What are all the messages I may see?

| Message | From | Meaning |
|---|---|---|
| `model-schema` check, "Model files: success/failure" | GitHub App | Files valid or not |
| `standards` check, "N blocking, M advisory" | GitHub App | Scripted rules, with line annotations |
| `ai-review` check, "N blocking, M advisory" or "No verdict" | GitHub App | AI plus scripted findings |
| Comment "Impact report" | Workflow bot | Downstream effects |
| Comment "AI review" | GitHub App | Verdict and findings |
| ERD preview comment | Workflow | Diagram link, or why there is none |
| Pin review comment | Workflow bot | What an `app.pin` move changes |
| "Recorded" / "Not recorded" | GitHub App | Answer to your `/decision` |
| Issue "Missing DA decision for #N" | GitHub App | A bypass merge nobody explained |

### What does an AI review comment look like?

Illustrative:

> **Not recommended.** This is advice: a data architect decides.
>
> **F1 · N-03 · blocking** `models/sqlserver/AdventureWorks2019/Sales.PromoCode.yaml` line 12
> primary key PromoKey should be named PromoCodeID
> Suggestion: rename the column.
>
> **Observations** (never block)
> - No owner contact is given for the new table.
>
> ## Similar tables
> **sqlserver.aw2019.sales.promo_code**
> - sqlserver.aw2019.sales.special_offer: related, suggests create new.
>
> Reviewed commit 1a2b3c4d. Rules 9f8e7d6c5b4a.

### How do I read each part?

| Part | Meaning |
|---|---|
| Verdict | Recommended = no blocking finding left. Not "approved" |
| `F1`, `F2` | Finding ids. You cite them in `/decision`. They can change between runs |
| Rule id | Look it up in `.app/standards/RULES.md` |
| Observations | Notes no rule covers. Never block |
| Similar tables | Candidates the AI judged not unrelated |
| Reviewed commit | Must equal the PR's latest commit |
| Rules hash | Which version of rules and exceptions applied |

### What do the failure texts mean?

| Text | Meaning | Do |
|---|---|---|
| "Not reviewed: fix the model-schema check first." | Invalid files | Author fixes |
| "The change is too large for the AI review." | Over 200,000 characters of model text | Review by hand. New tables were **not** checked for duplicates |
| "The review did not run: the duplicate search or the model call failed..." | Infrastructure or size | Read the Actions log; rerun |
| "The review did not complete: ..." | Bad or incomplete model output | Rerun; review by hand if it repeats |
| "This pull request changes no model file..." | Nothing to judge | Review the other files yourself |

**No verdict is always a failed check, never a silent pass.**

### Do I trust what the AI wrote?

Treat it as a colleague's notes. Verify blocking findings, and look for what is missing. PR
text can try to steer a model; the output is sanitised and cannot create links or mentions,
but its *judgment* can still be wrong.

### How do I see what I missed while away?

Ask the assistant "catch me up" (from your last look) or name a window ("last 2 weeks",
"since Monday"). It reads GitHub only and lists what waits on you first.

### What are the Telegram messages?

A demo-only extra that tells the DA and team inboxes when to act. They change nothing
about review or merge.

---

## 7. Duplicate entities

### How are duplicate tables prevented?

In layers:

1. **While drafting:** the assistant runs `tools.similar` before designing a new table and
   tells you what already exists.
2. **In CI:** `prepare` searches for the closest tables to each new one.
3. **The AI compares** each new table with each candidate.
4. **Code decides:** a "same concept" answer becomes a blocking M-01 finding, unless
   justified.
5. **The DA decides** in the end.

### How does the search work?

A small local embedding model (`all-MiniLM-L6-v2`, pinned revision) compares three signals:
table **name**, **definition** (name plus description) and **columns** (ignoring `rowguid`
and `ModifiedDate`). The three rankings are fused and the top 10 are kept. Nothing is
stored.

### What relationships can the AI return?

`same concept`, `subtype or role`, `same concept in another layer`, `related`,
`unrelated`, each with `reuse`, `extend` or `create new`. Only **same concept** blocks.

### How do I justify a table that looks like a duplicate?

Add a line **starting** with `Justification:` followed by the new table's name:

    Justification: Client holds legal entities that are not yet customers.

A table name mentioned later in the line does not count.

### What if the search fails?

No verdict, so `ai-review` fails. It never reports "no duplicates" when it could not look.
The same happens if the model skips a comparison it was asked for.

### What is NOT covered?

- New **columns** that duplicate other columns
- Duplicates **across models**
- Two **open PRs** adding the same thing
- Views
- Missing relationships

Ids are also unique, and `model-schema` rejects invalid references, but that is integrity,
not concept duplication.

### Does a renamed table count as new?

No, if it keeps its id.

---

## 8. Impact and breaking changes

### What counts as breaking?

Dropping or renaming a table or column, narrowing a type, making a column non-nullable, and
changing keys. Unclear type changes count as narrowing.

### What do the ratings mean?

| Rating | Meaning |
|---|---|
| **breaking** | A consumer that reads every column depends on it |
| **needs review** | Something downstream uses it, or a required column was added |
| **unknown** | No lineage shows a user. **This does not prove there is none** |
| **safe** | Not a breaking kind of change |

### Where does lineage come from?

`lineage/lineage.json` in the app. Part of it (consumers and ETL beyond the views) is
**synthetic** and marked so. Column use inside views is judged by name (or `SELECT *`).

### How does I-01 work?

A breaking change with known downstream use needs a `Justification:` line. The scripted
check accepts **any** non-empty `Justification:` line for all breaking changes in the PR, so
**the DA should check the reason covers each one**.

---

## 9. What a DA can do with a submission

### What are my options?

| Option | How |
|---|---|
| Approve and merge | **Files changed** > **Submit review** > **Approve**, then **Merge** |
| Request changes | A "Request changes" review citing the rule |
| Comment or ask | Ordinary PR comments |
| Reject | `/decision reject` plus "Request changes"; close if it is not coming back |
| Merge against a finding | `/decision approve-with-exceptions`, then bypass merge |
| Merge your own change | `/decision self-merge`, then bypass merge |
| Work on it together | Co-design session in the ERD editor |
| Get a second reading | Ask the assistant for `model-review` or `impact-preview` |
| Inspect locally | `gh pr checkout <n>`, `tools.preview`, `tools.erd_editor` |

### Can I approve some of the proposed changes and reject others?

Not directly: approval and merge apply to the whole pull request. The PR has to be changed
until it holds only what you accept.

| Way | How it works | Trade-off |
|---|---|---|
| Ask the author to revise | "Request changes" with comments on the rejected parts; the author removes or reworks them and pushes | The cleanest. Another round, and the checks and AI review rerun |
| Co-design session | Open the proposal in the ERD editor, remove or change what you reject; the assistant saves it with a Kept / Rejected / Added comment and reasons | Fastest, best record. If you push the save, you cannot approve (see below) |
| Split the proposal | The author opens separate PRs, so each is decided on its own | Best for independent changes. Nothing splits automatically |

If you push the co-design save, you are the last pusher, and `review-gate` stops you from
approving. You then need another DA to approve, a later push from the author, or a bypass
merge with a `/decision`.

`/decision` does not do partial approval: `accept`, `reject` and `defer` apply to AI
findings, not to tables, and `F1: reject` means the finding is wrong.

Rejected parts survive only in the PR comments and history; the decision log has no
per-table record. When removing a table, remove its relationships and subject area entries
too, or `model-schema` fails.

### Why is my merge button grey?

A check is missing or red, the branch is behind `main`, there is no code-owner approval, or
you are not signed in as a DA.

### Can I approve my own PR, or one I pushed to?

No. The author cannot approve their own PR, and the last push must be approved by someone
else. If there is no other DA, use `self-merge`.

### I typed "Approve" and it is still blocked.

That was a comment. Select the **Approve** option in **Submit review**.

### How do I write a `/decision`?

The verb must be **alone on the first line**:

    /decision approve-with-exceptions
    F1: reject - N-03 exempts legacy names
    F2: defer - #41
    reason: Fix is scheduled for next release.

| Decision | Use it for | Needs |
|---|---|---|
| `approve` | Nothing to explain | Nothing |
| `reject` | Must not merge as it is | `reason:` |
| `approve-with-exceptions` | Merging against a finding or failed check | `reason:` and a line per finding |
| `self-merge` | Merging your own change | `reason:` and a line per finding |

Dispositions: `accept` (fixed or will be fixed here), `reject` (finding is wrong; say why),
`defer` (valid; give the issue number).

Optional feedback on the AI:

    missed: K-02 models/sqlserver/AdventureWorks2019/Sales.SalesOrderHeader.yaml:12 - what it missed
    misread: F2 - what it got wrong

### Why did I get "Not recorded"?

You are not listed as a DA; someone else edited your comment; the PR is closed; the AI
review is for an older commit; the verb is wrong or not alone on its line; a finding id does
not exist; a finding has no disposition; a required `reason:` is missing; or a line could
not be read. The reply says which.

### Does a decision merge or block anything?

No. It is a **record**. Merging is the button; blocking is the checks and your review.

### What if the PR changes after my decision?

The decision applies to the commit and findings you saw. If they change, post it again.

---

## 10. Approved, rejected, closed

### What happens when a submission is approved?

The DA approves and merges. The models on `main` now include the change, the ERD preview is
removed, the team member is notified (demo), and the log gets a line with merge kind
`normal` and decision `approve`. No database changes. Lineage updates only at the next
extraction and pin move.

### What makes a merge "normal"?

A DA other than the author approved the **exact head commit**, and `model-schema`,
`standards` and `ai-review` all succeeded. Anything else is a **bypass**.

### What happens when a submission is rejected?

The official model is unchanged. The PR stays open for fixes, or is closed. A closed PR is
logged with `reject`. The rejection, and any `missed:` or `misread:`, stays in the log even
if the PR is later fixed and merged.

### Can a rejected change come back?

Yes: push fixes to the same PR, or open a new one.

### Can I add a decision after closing?

No. Post it before merging or closing. For a missing-decision issue, answer on the issue.

### How is a merged change undone?

With a new PR that reverses it, which goes through the same gate. History is never
rewritten.

---

## 11. Bypassing the rules

### What does it mean for a DA to bypass?

Merging a PR without everything the `review-gate` ruleset normally requires. GitHub offers
this to the `data-architects` team, **only through a pull request**.

### What can and cannot be bypassed?

| Requirement | Bypassable by a DA? |
|---|---|
| Code-owner approval | Yes |
| `standards` check | Yes |
| `ai-review` check | Yes |
| Branch up to date | Yes |
| `model-schema` check | **No** |
| Going through a PR (no direct push) | **No** |
| Force push or deleting `main` | **No** |
| Writing or rewriting the decision log | **No** |

### When is it legitimate?

A wrong finding, a justified exception, a valid issue deferred, the only DA merging their
own change, an AI outage or a change too large to review, or a planned migration.

### What happens when I bypass?

The merge is logged as `bypass`. With a matching `/decision approve-with-exceptions` or
`self-merge` on the merged commit, the log keeps your dispositions and reason. **Without
one, an issue "Missing DA decision for #N" is opened and assigned to whoever merged.**

### Does bypassing change the rule?

No. It applies to that PR only. For a recurring case, add a standing exception or change the
rule (section 15).

### Does the bypassed violation show up in later PRs?

No. Once on `main` it counts as existing, so it is not reported again. The log and the
deferred issue are your record.

### What is the risk?

What is merged becomes the official model that everyone builds on. A bypass is the one path
where a bad model can get in, which is why each needs a reason.

---

## 12. The decision log and metrics

### What is logged?

One JSON line per merged or closed PR: author, origin, who merged, merge kind, AI verdict on
the merged commit, number of AI runs, change classes, impact, decision, per-finding
dispositions, missed and misread notes, reason and dates.

### Can it be edited?

Only the GitHub App can write `decision-log`, and nobody can force push or delete it. Test
entries therefore stay.

### How good is the AI review?

    git fetch origin
    .venv/Scripts/python -m tools.metrics

Counts by origin, using your `missed:` and `misread:` lines. It is only as good as what DAs
record.

---

## 13. Security and trust

### Can a PR weaken the checks that judge it?

No. Workflows, app commit, rules and people are all taken from `main`. A branch that
rewrites a workflow has its version ignored.

### Can a PR leak the secrets?

PR code is not executed, fork PRs run no secret-bearing jobs, keys sit in the `trusted`
environment, and the model key and the App key are never in the same job.

### Can someone inject instructions into the AI through a description or column name?

They can try. Every PR line is numbered and treated as data, the model has no tools, its
output is validated against a schema and the rule catalog, and code sets the verdict. The
model's judgment could still be influenced, so a DA decides.

### Is anything public?

The demo models repository is public: submitting publishes your change. The assistant warns
you and asks first.

### What is sent to the model provider?

The prompt described in section 2: model metadata and the PR description, not table data.

### Is the local ERD editor safe?

It listens on `127.0.0.1` only, checks the request's host and origin, and never runs a git
write.

---

## 14. ERD diagrams and co-design

### How can I see the model as a diagram?

| Tool | Command | What |
|---|---|---|
| Viewer | `python -m tools.erd_html` | Read-only page |
| Editor | `python -m tools.erd_editor --model <name>` | Edit tables and relationships |
| PR preview | automatic | Link on the PR, changes marked |

### Does the editor publish anything?

No. It edits your working files. Submitting is a separate step.

### What are its gotchas?

It edits the branch you are on (get onto a `model/` branch first), and rewriting a file
**drops YAML comments**.

### What are the size limits?

Up to 150 tables load directly, up to 1,500 with your consent, more is refused.

### What is co-design?

A DA and a team member work one proposal in the editor, usually with a shared screen. The DA
keeps, rejects or adds elements; the assistant saves to the PR branch with a
Kept / Rejected / Added comment. `◆` marks what changed since your last save. It is not
real-time sync, and it does not change who approves. Each save reruns the checks. A DA who
pushes a save cannot then approve that PR (section 9).

---

## 15. Changing the rules and the app

### How do I change a rule?

Edit `standards/rules.yaml` in the app, regenerate `RULES.md`
(`python -m tools.rules_md`), open a PR, release, then a DA approves the pin move. A new
scripted rule also needs a check in `tools/checks.py`.

### When does the change take effect?

When the `app.pin` PR merges in the models repository. Then everyone runs
`scripts/bootstrap` again.

### What is the pin review?

A comment on an `app.pin` PR listing what the move changes, with rules, checks and
who-decides files first. Read it before approving.

### How do I add a DA?

Change `config/project.yaml` in the models repository (a DA approves) and add them to the
GitHub team. `scripts/configure --check` reports what is missing.

### Can another organisation use this?

Yes: see `adopting.md`.

### Where do the demo models come from?

Extracted from SQL Server: `AdventureWorks2019` and `AdventureWorksDW2019`.
`scripts/reload-demo` restores the baseline (`--local` for a private branch, `--pr` for the
shared demo).

---

## 16. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `model-schema` red | Invalid file, id, prefix or reference. Fix it; no bypass |
| `standards` red | A blocking scripted rule. Fix, or ask the DA |
| `ai-review` red | Findings or no verdict. Read the comment |
| PR stays draft | AI has not passed the latest commit |
| Rename shown as drop plus add | The id changed. Restore it |
| Added a justification, still failing | Line must start `Justification:`; for M-01 the table name must follow |
| "Tools out of date" | `app.pin` moved. `scripts/bootstrap`, restart `claude` |
| Branch behind `main` | Rebase or merge `origin/main`, push |
| No checks at all | PR is from a fork or not into `main` |
| No ERD preview | Fork, scope too large, or Pages not enabled |

---

## 17. Limits

- SQL Server only.
- The AI can be wrong and varies between runs.
- Lineage is partial and partly synthetic.
- Duplicate detection: new tables, one model at a time.
- Extracted columns are all `unclassified`; personal-data tags are expected later.
- Very large changes get no AI review.
- Some decision paths are covered by tests but were not verified live
  (`decisions-results.md`).

---

## 18. Glossary

| Term | Meaning |
|---|---|
| DA | Data architect: may approve model changes |
| PR | Pull request |
| App / models repository | Tools and rules / the models |
| Pin (`app.pin`) | The app commit CI runs |
| Blocking / advisory | Fails the check / informs only |
| Verdict | Recommended or not recommended |
| Finding / observation | Rule violation / note without a rule |
| Bypass | A DA merge without the normal approval or checks |
| Disposition | Your answer to a finding: accept, reject, defer |
| Lineage | What depends on what |
| Stable id | An id that survives renames |
| Stub | A referenced table not loaded in a diagram |

---

**More detail:** `user-guide-team.md`, `user-guide-da.md`, `system-design.html`,
`co-design.md`, `erd-editor.md`, `erd-viewer.md`, `releasing.md`, `adopting.md`.
