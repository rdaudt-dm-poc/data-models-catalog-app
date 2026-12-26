# Adopting the catalog in your own organization

This is the end-to-end procedure for running the catalog under your own GitHub
organization. In these documents `<org>`, `<models-repo>`, `<app-repo>`, `<da-team>` and
`<da-login>` stand for your organization, the two repository names, the team of data
architects and the login of one of them.

Two repositories are involved. The **app repository** (this one) holds the tools and
rules. The **models repository** holds the models, the workflows and the deployment's
settings, and runs the app at the commit its `app.pin` names. Everything that is
specific to your deployment lives in the models repository, in
`config/project.yaml`; nothing in the app needs editing.

`python -m tools.configure --check` (through `scripts/configure` in the models repository)
reads your settings and GitHub and prints what is missing, with the command that fixes
it. Run it after every step below; it never changes GitHub itself.

## 1. Prerequisites

- A GitHub **organization** (a personal account cannot have teams, so it cannot hold the
  data architect team). You need to own it.
- git, Python 3.12, the GitHub CLI signed in as an organization owner (`gh auth login`),
  and Claude Code if you will use the assistant.
- An Anthropic API key for the AI review (optional: set `ai_review: false`).

## 2. Create the repositories

1. Fork or copy the app into `<org>/<app-repo>`, then tag a release (see
   [`releasing.md`](releasing.md)).
2. Create `<org>/<models-repo>` from the models repository's content and clone both.
3. In the app, protect `main` with a pull request and the `tool-tests` check
   (the demo's `app-main` ruleset), so changes here stay ordinary software.

## 3. Write your settings

In the clone of the models repository:

    scripts/configure.ps1        # Windows; scripts/configure.sh elsewhere

It asks for the organization, both repository names, the data architect team, the first
data architect's login and which optional integrations are on (Telegram for now), then writes
`config/project.yaml`, `.github/CODEOWNERS` and the `repo:` line of `app.pin`. To run it
without questions, put the answers in a file and pass `--answers`:

    org: <org>
    models_repo: <models-repo>
    app_repo: <app-repo>
    da_team: <da-team>
    first_da: <da-login>
    features: {ai_review: true, erd_preview: true}
    integrations:
      telegram: {enabled: false}
    people:
      <another-login>: project

    scripts/configure.sh --answers answers.yaml

If `config/project.yaml` already exists and differs, the command shows the difference and
stops; `--force` replaces it. `config/project.yaml` is the only place that lists who is a
data architect (`da`) or a project team member (`project`). It is read from `main`, never
from a pull request, and CODEOWNERS requires a data architect to approve changes to it.

Then edit `app.pin`: set `sha:` to the full commit id of your release and `tag:` to its name.

## 4. Create the data architect team

`scripts/configure --check` prints these commands when the team is missing or lacks a
data architect:

    gh api -X POST orgs/<org>/teams -f name=<da-team> -f privacy=closed
    gh api -X PUT orgs/<org>/teams/<da-team>/memberships/<da-login> -f role=member

## 5. Create the GitHub App

The checks report as a GitHub App, so that branch rules can require them. Create an App
owned by the organization, install it on `<models-repo>` only, and give it these
repository permissions: Checks (read and write), Contents (read and write), Issues (read
and write) and Pull requests (read and write). Generate a private key.

Its **slug** is the last part of its page address on GitHub. Its **client ID** is on the
same page.

## 6. Set secrets and variables

The workflows read these from the models repository. The commands ask for each value;
never put a value on a command line.

| Name | Kind | Where | Holds |
|---|---|---|---|
| `APP_CLIENT_ID` | variable | the `trusted` environment, or the repository | the App's client ID |
| `APP_SLUG` | variable | the repository | the App's slug (the notify workflow compares it with the check's app) |
| `APP_PRIVATE_KEY` | secret | the `trusted` environment | the App's private key |
| `ANTHROPIC_API_KEY` | secret | the `trusted` environment | the AI review's model key (only if `ai_review`) |
| `TELEGRAM_BOT_TOKEN`, `CHAT_DA`, `CHAT_MEMBER` | secrets | the repository | demo notifications (only if `integrations.telegram.enabled`) |

    gh api -X PUT repos/<org>/<models-repo>/environments/trusted
    gh variable set APP_SLUG -R <org>/<models-repo>
    gh variable set APP_CLIENT_ID -R <org>/<models-repo> --env trusted
    gh secret set APP_PRIVATE_KEY -R <org>/<models-repo> --env trusted
    gh secret set ANTHROPIC_API_KEY -R <org>/<models-repo> --env trusted

The `trusted` environment holds the keys because only workflows that run `main`'s code
may use them; restrict its deployment branches to `main`.

## 7. Apply the rulesets

The four rulesets are committed in the models repository as templates
(`.github/rulesets/*.json`) with placeholders for ids that differ per organization. Render
them with your ids, then create each one:

    scripts/configure.sh --render-rulesets rendered
    gh api -X POST repos/<org>/<models-repo>/rulesets --input rendered/review-gate.json
    gh api -X POST repos/<org>/<models-repo>/rulesets --input rendered/model-integrity.json
    gh api -X POST repos/<org>/<models-repo>/rulesets --input rendered/log-writers.json
    gh api -X POST repos/<org>/<models-repo>/rulesets --input rendered/log-history.json

Rendering needs the team and the `APP_SLUG` variable to exist, so do steps 4 to 6 first.
Apply the rulesets last: `review-gate` makes the next change need an approval.

## 8. Optional features

- **ERD preview** (`erd_preview`): publishes a page per pull request through GitHub Pages.

## 8.1 Optional integrations

Integrations with outside services are off unless `config/project.yaml` turns them on:

    integrations:
      telegram:
        enabled: true      # write true or false; anything else, or a missing entry, means off

Every integration is switched the same way, and settings it needs later sit next to
`enabled`. The workflows read the switch from `main` through
`scripts/integration-enabled.sh <name>`, in a `gate` job that the sending jobs `need`.
Off means nothing is sent and nothing fails. On without its secrets means a warning in the
run and nothing sent. `scripts/configure --check` lists the secrets an enabled integration
needs.

- **Telegram** (`integrations.telegram.enabled`): demo notifications, see
  [`demo-notifications.md`](demo-notifications.md). The data architects it addresses come
  from `config/project.yaml`. It was `features.telegram` in v0.10.0 and earlier; the check tells you
  to move it.

To add an integration (OpenMetadata, Jira, ...): add an entry to `INTEGRATIONS` in
`tools/integrations.py` (label, secrets, workflow files), give its workflows a `gate` job like
the one in `notify-pr.yml` that runs `scripts/integration-enabled.sh <name>`, and list its
secrets in the table above.

## 9. First pull request

Commit the files from step 3 on a branch, open a pull request and merge it. The first
change needs your own approval or the data architect path described in
[`user-guide-da.md`](user-guide-da.md); after that the normal flow applies.

## 10. Keep `configure --check` clean

    scripts/configure.sh --check

It reports `ok`, `warning` or `error` for each setting, and exits 1 on any error. Add
`--no-github` to check only the files. Run it after changing the team, rotating a key, or
moving `app.pin`.

## 11. Updating to a new app release

Release the app (see [`releasing.md`](releasing.md)), then move `app.pin` in the models
repository through a pull request. The pin review comment lists what the new release
changes in the rules and who may decide.
