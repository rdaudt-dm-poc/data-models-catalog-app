# Optional integrations: one on/off switch each

Status: awaiting approval. Size: small change (config + one script + gating), two repositories.

## Why

The demo sends Telegram notifications. People who clone the repositories may not want them, and
more optional integrations (OpenMetadata, Jira, others) are coming. We want one consistent way to
say an integration is on or off, and every consumer must honour it without breaking.

## Today

- `config/project.yaml` (models repo, read from `main`) has `features.telegram`. Validation and
  `tools/configure.py` know it. Nothing enforces it: `notify-pr.yml` and `notify-review.yml` in the
  models repo send whenever the secrets exist.
- The workflows already read `config/project.yaml` from `main` through `scripts/da-logins.sh`.

## Goals

- One switch per integration, same shape for all, default off.
- Switch off: nothing is sent, nothing fails, no red check on a PR.
- Adding an integration = one registry entry + its own gated workflows.

## Non-goals / anti-goals

- No Jira or OpenMetadata code now.
- `ai_review` and `erd_preview` stay under `features` (internal parts, not external services).
- No failure when an integration is on but its secrets are missing (warn and skip).

## Approaches considered

- A. Check the flag in every send step: repeated in about five places. Rejected.
- C. Composite action: heavier, needs a checkout first. Rejected.
- **B. One `gate` job per workflow (chosen):** send jobs `needs: gate`. Reusable by any integration.

Config shape, chosen: separate `integrations:` section (room for per-integration settings later)
over flat flags in `features`.

## Design

**Config** (models repo `config/project.yaml`):

    integrations:
      telegram:
        enabled: false

An absent section, absent integration, or non-boolean `enabled` means off (the validator reports a
non-boolean). `features.telegram` is removed; the validator says "moved to
integrations.telegram.enabled". Future per-integration settings sit next to `enabled`.

**App repo (this one)**
- `tools/integrations.py`: registry (name, secrets needed, workflow files it owns) and
  `integration_enabled(name, models=None)`, the only reader of the section.
- `tools/project_config.py`: validate `integrations` from the registry (unknown name, bad type).
- `tools/configure.py`: prompt, required secrets and the "workflow missing" warning come from the
  registry; the file it writes uses the new shape.
- `config/project.example.yaml`, `docs/adopting.md`, `docs/demo-notifications.md`, system design
  page: new shape, plus a short "adding an integration" recipe.
- Tests for validation, the accessor, configure output, and the shell script.

**Models repo**
- `scripts/integration-enabled.sh <name>`: prints `true` or `false` from `config/project.yaml`
  (same awk style as `da-logins.sh`; default `false`).
- `notify-pr.yml`, `notify-review.yml`: first job `gate` checks out `main` (sparse: the file and the
  script), runs the script, and when enabled but `TELEGRAM_BOT_TOKEN` is empty emits a
  `::warning::` and reports disabled. Existing jobs get `needs: gate` and
  `if: needs.gate.outputs.enabled == 'true' && <existing condition>`.
- `config/project.yaml` migrated to the new shape (keeps telegram on for the demo).
- Layout test: every workflow listed in the registry for an integration contains the gate.

## Delivery

App change by pull request (`tool-tests`), then release and pin move per `docs/releasing.md`. The
models repo change needs a data architect's approval and must land with the pin move, since the old
validator rejects `integrations` and the new one rejects `features.telegram`. I will prepare both
but not push or merge without asking.

## Left to the builder

Registry field names, exact warning text, how the script is tested on Windows.
