# Handoff: implement data classification from a catalog

Written 2026-12-28, before a context reset. Implementation has **not** started.

## Start here

1. Read the plan: `docs/superpowers/plans/2026-12-28-data-classification-from-catalog.md`.
2. Read the spec: `docs/superpowers/specs/2026-12-28-data-classification-from-catalog-design.md` (approved; later switched, with the user's agreement, to a SQL Server export).
3. Invoke `superpowers:executing-plans`. The user chose **Native**: implement every task in the session, then one fresh reviewer on the most capable model checks the whole branch.

## State

- On `main`; nothing committed. Create `feat/catalog-classification` first.
- Commit the spec, the plan and this file with Task 1.
- Other untracked files predate this work and must **not** be committed: `docs/prd-awride-subscription.md`, `docs/superpowers/ERD-EDITOR-WHATS-NEXT.md`, `docs/superpowers/plans/2026-12-26-requirements-record.md`, `docs/superpowers/specs/2026-12-26-requirements-record-design.md`.
- **Ask before** pushing, merging, tagging, moving `app.pin` or changing anything on GitHub.

## User decisions

- This is a POC for a demo.
- Privacy findings warn and never block; the DA must be made aware.
- Classification lives in the fake catalog, not in model files and not in OpenMetadata.
- Exposure of tags in public repositories is accepted for the POC.
- The made-up policy must make sense for Adventure Works.

## Useful facts

- All `classification` values in the current models are `unclassified`.
- `tools/diff_classify.py` ignores classification, relationships, indexes, owner and view SQL.
- `grep -r` from the repository root hangs on `.venv`; use `git grep`.
- In Git Bash, `git show origin/main:path` needs `MSYS_NO_PATHCONV=1`.
- The models clone is `D:\projects\dmc-da` (Task 8); it has untracked `.claude/` and `scripts/init.ps1`, to leave alone.

## Parked (not part of this work)

AI auto-approval of low-risk team member changes. Proposed: rules in code decide eligibility, the AI can only veto, a bot machine account in an `ai-approvers` team co-owns `/models/`. Not approved and not written up. It must treat any privacy flag as ineligible.

Also noted: on this machine `gh`'s active account is the DA (`rdaudt`), so any local session could approve as the DA.
