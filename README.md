# data-models-catalog-app

The app behind the data models catalog: the checks, the AI review, the impact
report, the ERD viewer and editor, the decision log tools and the guidance for the
modeling assistant. The models are in
`<org>/<models-repo>`, which
runs this code at the exact commit its `app.pin` names.

This repository is managed like ordinary software: a pull request and the
`tool-tests` check, no data architect approval. See `CLAUDE.md`. Releases and pin
moves: `docs/releasing.md`.

In these documents `<org>`, `<models-repo>`, `<app-repo>` and `<da-login>` stand for your GitHub
organization, the two repository names and the login of a data architect. The demo's own accounts
appear only in the worked-example documents (`docs/demo-setup.md`, `docs/demo-script.md`,
`docs/e2e-walkthrough.md`).

## Run it for your own organization

[`docs/adopting.md`](docs/adopting.md) - create the repositories, write `config/project.yaml`
with `scripts/configure`, set up the GitHub App, secrets and rulesets, and check the result.

## User guides

- **Project team members:** [`docs/user-guide-team.md`](docs/user-guide-team.md) - draft a
  change and send it for review, with the assistant or without it.
- **Data architects:** [`docs/user-guide-da.md`](docs/user-guide-da.md) - review, decide,
  record a decision and co-design, with the assistant or without it.

## Requirements from Jira and Confluence

[`docs/requirements-from-jira.md`](docs/requirements-from-jira.md) - install the Atlassian MCP server
(`claude mcp add --transport http --scope user atlassian https://mcp.atlassian.com/v2/mcp`),
retrieve a PRD with its epics and stories, and model from them.

## System design

[`docs/system-design.html`](docs/system-design.html) describes how the solution works: actors,
repositories, data model, workflows, governance and the ERD tooling, with diagrams you can step
through. It is a single page; open the file in a browser after cloning.

## Start exploring with fresh data

The models repository holds the two AdventureWorks databases as extracted, in the
current format. To start (or start over) from that baseline, in a clone of it:

    scripts/reload-demo.ps1          # Windows; .sh elsewhere. A local branch, nothing pushed

A data architect resets the shared demo with `--pr`. Re-extracting from SQL Server
(Windows only): `docs/releasing.md`, "Lineage and extraction".

## Run it

You need Python 3.12.

    python -m venv .venv
    .venv/Scripts/python -m pip install -r requirements.txt
    .venv/Scripts/python -m pytest -q

On macOS and Linux the interpreter is `.venv/bin/python`. The tools work on the
models repository you run them in, or on `DMC_MODELS_ROOT` (see `tools/paths.py`).

## Drafting a change with the assistant

You need git, Python 3.12, the GitHub CLI (`gh auth login`) and Claude Code.
Clone the models repository, run `scripts/bootstrap`, run `claude` in it, and describe
what you need, for example "we need to record which promotion code a customer used on
an order". It asks what it needs, edits the model files, shows the impact and opens a
draft pull request after you confirm.

The assistant's skills are in `authoring/skills/`:

| Skill | Use |
|---|---|
| `start-session` | Start a modeling session and get brought up to date |
| `model-change` | Add, change, drop or rename tables, columns, keys and relationships |
| `erd-editor` | Open the models in the local ERD editor |
| `retrieve-requirements` | Copy a PRD, its Jira epics and stories into the git-ignored `requirements/` folder (needs the Atlassian MCP server, see `docs/requirements-from-jira.md`) |
| `impact-preview` | Who and what a change affects |
| `model-review` | Review a change against the standards |
| `open-model-pr` | Send a drafted change as a pull request; follow its status |
| `recent-activity` | For a data architect: what happened on the pull requests lately |
| `da-decision` | For a data architect: record a decision on a pull request |

## Seeing and editing the models as a diagram

- **ERD viewer** (read-only): `python -m tools.erd_html` writes one interactive HTML
  page, either of the models as they are or as a preview of a pull request with the
  change drawn on it. See `docs/erd-viewer.md`.
- **ERD editor** (local): `python -m tools.erd_editor --model <name>` starts a local
  editor with a form and YAML panel on the left and a live diagram on the right. It
  saves model files and never runs git writes; the assistant opens the pull request.
  Optional. See `docs/erd-editor.md`.
- **Co-design** (a data architect and a project member working one proposal in the editor
  over several sessions): skill `co-design`, `--since` marks. See `docs/co-design.md`.

## Recording a decision

A data architect records why a change is rejected, or merged through the bypass,
in a pull request comment. The checks app answers whether it was recorded.

    /decision approve-with-exceptions
    F1: reject - N-03 exempts legacy AdventureWorks names
    F2: defer - #41
    reason: Only DA available this week.

Decisions are `approve`, `approve-with-exceptions`, `reject` and `self-merge`.
A rejection can add `missed: <rule> <file>:<line> - <what>` and
`misread: F2 - <what>`. Every merged or closed pull request adds a line to
`decisions.jsonl` on the `decision-log` branch, and a bypass merge nobody
explained opens an issue. To see what the log says about the AI review:

    git fetch origin && python -m tools.metrics

## What is where

| Path | Content |
|---|---|
| `tools/` | The checks (`validate`, `standards`), `review` (AI review), `impact`, `routing`, `decisions`, `metrics`, `pin_review`, `activity`, `session_status`, `preview`, the ERD tools (`erd_*`) and `extract` |
| `standards/` | `rules.yaml` defines the 15 modeling standards; `RULES.md` is generated from it; `exceptions.yaml` lists approved exceptions |
| `platforms/<id>/` | `platform.yaml`, `schema.json` (what a model file may contain) and `guidance.md`. Adding one: `docs/adding-a-platform.md` |
| `schema/`, `lineage/`, `config/people.yaml` | The `model.yaml` manifest schema, view dependencies and links, and a fallback list of data architects (the deployment's own list is `config/project.yaml` in the models repository) |
| `authoring/` | What the assistant gets in the models repository: `CLAUDE.md`, `skills/`, the pull request template |
| `scripts/` | `install-adventureworks.ps1`: restores the two AdventureWorks sample databases on a SQL Server for `tools.extract`. See `docs/install-adventureworks.md` |
| `tests/` | Tests. `tests/fixtures/models/` is a sample copy of the models, for tests only |
| `docs/` | The two user guides, requirements from Jira, design, release steps, ERD viewer and editor, demo setup and test results |

Models live in the models repository as `models/<platform>/<model>/<file>.yaml` with a
`model.yaml` per model. `python -m tools.extract` regenerates them from SQL Server.
