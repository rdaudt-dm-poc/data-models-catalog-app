# data-models-catalog-app

The app behind the data models catalog: the checks, the AI review, the impact
report, the decision log tools and the guidance for the modeling assistant. The
models themselves are in the models repository, `rdaudt-dm-poc/data-models-catalog`,
laid out as `models/<platform>/<model>/<file>.yaml` with a `model.yaml` manifest per model.

This is ordinary software. Change it with a pull request and the `tool-tests`
check. No data architect approval is needed to merge here.

## What is where

| Path | Content |
|---|---|
| `tools/` | The checks, review, impact, routing, decisions, metrics and extraction tools |
| `tests/` | Tests. `tests/fixtures/models/` is a sample copy of the models, only for tests |
| `standards/` | `rules.yaml` is the only definition of a rule; `RULES.md` is generated from it; `exceptions.yaml` lists approved exceptions |
| `platforms/` | One folder per target platform: `platform.yaml`, `schema.json` (what a model file may contain), `guidance.md`. See `docs/adding-a-platform.md` |
| `schema/`, `lineage/`, `config/people.yaml` | The manifest schema (`model.yaml`), dependencies, and who is a data architect |
| `authoring/` | What the modeling assistant gets in the models repository: `CLAUDE.md`, `skills/`, the pull request template |
| `docs/` | Design, demo setup and test results |

## Running it

    python -m venv .venv
    .venv/Scripts/python -m pip install -r requirements.txt
    .venv/Scripts/python -m pytest -q

On macOS and Linux the interpreter is `.venv/bin/python`. The tools work on the
models repository you run them in (or `DMC_MODELS_ROOT`); see `tools/paths.py`.

## How a change reaches the models repository

The models repository runs this code at the exact commit its `app.pin` names.
Merging here changes nothing there until a data architect approves a pull request
that moves `app.pin`. Changes to `standards/`, `schema/`, `platforms/`, `lineage/` or
`config/people.yaml` change what the checks enforce and who may decide, so say so
in the pull request that merges them.

Steps for a release and a pin move: `docs/releasing.md`.

## Rules

- Nothing here reads a rule from memory: rules are defined only in `standards/rules.yaml`.
  `standards/RULES.md` is regenerated with `python -m tools.rules_md`.
- Workflow files for the models repository are not here. The model checks run from
  the models repository, using this code.
