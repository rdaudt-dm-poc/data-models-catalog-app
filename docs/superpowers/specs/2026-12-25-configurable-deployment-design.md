# Configurable deployment: adopting the solution in your own organization

Date: 2026-12-25. Status: draft, awaiting approval.

## Intent

The solution runs today for one organization and two accounts. Anyone who clones it has to find and
change identifiers scattered over two repositories and the GitHub settings. This work makes the
deployment-specific values explicit, held in one place, checked by a command, and documented, so
someone can adopt the solution by entering their own organization, repositories and people.

The code under `tools/` is already free of accounts and organizations. The work is in configuration,
the models repository's workflows, GitHub-side setup, documents and tests.

## Audience

1. Someone who forks both repositories into their own organization to run the demo.
2. A team that adopts the solution for real models (production rulesets, their own GitHub App,
   their own secrets).

Both are in scope; the second adds the GitHub-side phases.

## Goals

- One source of truth for deployment values. "Who is a data architect" is stated once.
- Nothing in code, workflows or documents names a particular organization or person, except as an
  obvious placeholder or a labelled worked example.
- A command (`configure`) that writes the file-based settings from a few answers, and a read-only
  command (`configure --check`) that reports what is missing, locally and on GitHub, and prints the
  exact commands to fix it.
- A guide, "Adopt this in your own organization", that a stranger can follow end to end.
- Upstream updates stay easy to take: a cloner's values live in files that upstream never changes.

## Non-goals and anti-goals

- No automatic changes to GitHub (teams, rulesets, secrets, apps). The tool prints commands; a person
  runs them. This follows the repository's rule on actions that affect shared state.
- No new runtime dependency: Python standard library plus what the app already uses (`PyYAML`).
- Not a multi-tenant service. One deployment is one organization and one pair of repositories.
- Failure even if it works: the DA list can be changed by a pull request without DA approval, or a
  pull request can grant itself a role.

## Constraints

- Role data is read from `main`, never from the pull request (existing rule).
- `CODEOWNERS` cannot read configuration; it can only name a team, so `configure` writes it.
- The models repository runs the app at the exact commit `app.pin` names. A release of the app and
  the matching models-repository change must be coordinated (`docs/releasing.md`).
- Changes to `standards/`, `schema/`, `platforms/`, `lineage/` or `config/people.yaml` are called out
  in the pull request (project rule).
- The two repositories are changed by separate pull requests. The models repository's pull request
  needs a data architect's approval and passes the AI review.

## Approaches

1. **One config source, derive the rest, `configure` and `configure --check` (chosen, per the
   recommendation you approved).**
2. Template repositories with placeholder tokens: one-shot, drifts from upstream, keeps the
   duplicated DA list.
3. Environment variables only: CI needs committed values and `CODEOWNERS` cannot read them.

## Design

### Where the values live

Today `config/people.yaml` is in the app repository, so a cloner would have to fork the app to
change who is a data architect, and every upstream release would conflict.

**Decision (my call, to confirm):** deployment values move to the models repository, which already
owns deployment values such as `app.pin`:

```
config/project.yaml     # models repository
  org: <organization>
  models_repo: data-models-catalog
  app_repo: data-models-catalog-app
  da_team: data-architects           # GitHub team slug used in CODEOWNERS
  features:
    ai_review: true
    erd_preview: true
    telegram: false
  people:
    <login>: da | project
```

The app reads it from the models root (`DMC_MODELS_ROOT` or the git toplevel), from the base branch
in CI. The app repository keeps `config/people.example.yaml` and `config/project.example.yaml`, which
`configure` copies; `config/people.yaml` is removed from the app after a transition release that reads
both (models repository first, app file as fallback). Changes to the file in the models repository
need a data architect, because `CODEOWNERS` covers `*`, which is the same protection `app.pin` has.

### Derived, not asked

- Repository names in workflows and tools: from `github.repository`, `GITHUB_REPOSITORY`, or the
  `origin` remote, as the tools already do. No workflow names a repository.
- The DA login in `notify-pr` and `notify-review`: read from `config/project.yaml` on `main` instead
  of the hard-coded login.
- `app.pin` `repo`, `CODEOWNERS` team: written by `configure` from `org`, `app_repo` and `da_team`.

### Commands

`scripts/configure` (PowerShell and shell, like `scripts/bootstrap`), run in the models repository:

- `configure` asks for the organization, repository names, DA team slug, the first DA login, and the
  optional features; it writes `config/project.yaml`, `app.pin`'s `repo`, and `.github/CODEOWNERS`.
  With `--answers FILE` it runs without prompts. It never overwrites a different existing value
  without `--force`, and it shows the diff first.
- `configure --check` writes nothing. It reports file-level problems (placeholders left, the DA list
  empty, `CODEOWNERS` team differs from `da_team`, `app.pin` repo differs from `app_repo`) and, using
  `gh` when signed in, GitHub-side state: organization and repositories exist, the team exists and
  lists the DAs, rulesets match the committed definitions, the GitHub App is installed, and which
  required secrets and variables are missing. For each gap it prints the command to run. Without `gh`
  it reports only file-level findings and says so.

The logic lives in `tools/configure.py` in the app (testable, no network except `gh` calls, which are
injected in tests); the scripts are thin launchers.

### GitHub-side definitions

Rulesets and the team become files in the models repository (`config/github/rulesets/*.json`,
`config/github/team.yaml`) with a documented apply step (`gh api` commands). `configure --check`
compares live state with these files. The GitHub App is created through a documented manifest with the
permissions the workflows need; the guide lists the secret and variable names
(`ANTHROPIC_API_KEY`, `APP_PRIVATE_KEY`, `APP_CLIENT_ID`, and the Telegram secrets when enabled).

### Documents and tests

- Documents use `<org>`, `<models-repo>`, `<app-repo>` and `<da-login>` placeholders. The demo's
  real values appear only in `docs/demo-setup.md`, labelled as the worked example.
- Tests and fixtures use neutral sample logins (`alice`, `bob`) instead of real ones.
- `docs/adopting.md`: the end-to-end guide (prerequisites, create the organization and repositories,
  run `configure`, apply GitHub-side definitions, create the App, set secrets, first pull request,
  run `configure --check` until clean). It is linked from the README and the system design page.
- The system design page gains a "Configuration" subsection and its model of the deployment.

## Phases

1. **Neutralize.** Placeholders in documents, neutral samples in tests and fixtures.
2. **One source of truth.** `config/project.yaml`; the app reads it (with the fallback); the notify
   workflows and routing read the DA list from it; repository names derived.
3. **`configure` and `configure --check`** (file-level and GitHub-side checks), with tests.
4. **GitHub-side definitions:** rulesets, team and App manifest as files, plus the apply steps.
5. **Adoption guide**, README and system design updates.

Phases land as separate pull requests, app repository first for 1 and 3, both repositories for 2 and 4.
Each release step follows `docs/releasing.md`; the models repository pull requests move `app.pin`.

## Left to the builder

File names inside `config/github/`, prompt wording, the exact `gh` commands printed, and the layout
of `docs/adopting.md`.

## Decisions to confirm

- Deployment values move to the models repository (`config/project.yaml`); the app keeps only
  examples, with a transition release that reads both.
- Notifications and routing read the DA list from `config/project.yaml` on `main`.
- `configure` never changes GitHub; `--check` only reads and prints commands.
- Phases are separate pull requests per repository; this needs your approval for every push and
  merge, and a data architect's approval on the models repository pull requests.
