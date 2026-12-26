"""Optional integrations with outside services (Telegram now; OpenMetadata, Jira, ... later).

Each one has a single on/off switch in the deployment's config/project.yaml:

    integrations:
      telegram:
        enabled: true      # settings of the integration can sit next to `enabled`

Off is the default: a missing section, a missing integration or a malformed value all mean off.
This module is the only reader of the section on the app side. The workflows read the same switch
through scripts/integration-enabled.sh in the models repository.

To add an integration: add an entry to INTEGRATIONS, gate its workflows with a `gate` job that runs
scripts/integration-enabled.sh <name> (see docs/adopting.md), and document its secrets.
"""

from dataclasses import dataclass
from pathlib import Path

from tools import project_config


@dataclass(frozen=True)
class Integration:
    label: str                      # how the person running configure hears about it
    secrets: tuple[str, ...]        # repository secrets its workflows need when it is on
    workflows: tuple[str, ...]      # workflow files in the models repository that belong to it


INTEGRATIONS: dict[str, Integration] = {
    "telegram": Integration(
        label="demo-only Telegram notifications",
        secrets=("TELEGRAM_BOT_TOKEN", "CHAT_DA", "CHAT_MEMBER"),
        workflows=("notify-pr.yml", "notify-review.yml"),
    ),
}


def is_enabled(data: dict, name: str) -> bool:
    """Whether the parsed project file turns `name` on. Anything but a literal true is off."""
    section = data.get("integrations")
    entry = section.get(name) if isinstance(section, dict) else None
    return isinstance(entry, dict) and entry.get("enabled") is True


def integration_enabled(name: str, models: Path | None = None) -> bool:
    """Whether the deployment turned the integration on. Unknown names are off."""
    return name in INTEGRATIONS and is_enabled(project_config.load_project(models), name)


def problems(data: dict) -> list[str]:
    """Human-readable problems with the `integrations` section, each naming its key."""
    out = []
    if "telegram" in (data.get("features") or {}):
        out.append("features.telegram: moved to integrations.telegram.enabled")
    section = data.get("integrations")
    if section is None:
        return out
    if not isinstance(section, dict):
        return out + ["integrations: must be a mapping of integration name to its settings"]
    for name, entry in section.items():
        if name not in INTEGRATIONS:
            out.append(f"integrations.{name}: unknown integration (known: {', '.join(INTEGRATIONS)})")
        elif not isinstance(entry, dict):
            out.append(f"integrations.{name}: must be a mapping with an `enabled` key")
        elif not isinstance(entry.get("enabled"), bool):
            out.append(f"integrations.{name}.enabled: must be true or false")
    return out
