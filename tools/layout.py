"""Where model files live: models/<platform>/<model>/<table>.yaml, plus a model.yaml manifest.

The manifest holds {platform, subject_areas: {AreaName: [object id, ...]}}. All
functions work on {repo-relative path: file text} mappings and touch no disk.
"""

from tools import yamlio
from tools.platforms import Platform

MANIFEST = "model.yaml"


def _parts(path: str) -> list[str] | None:
    parts = path.replace("\\", "/").split("/")
    return parts if len(parts) == 4 and parts[0] == "models" else None


def is_manifest(path: str) -> bool:
    parts = _parts(path)
    return parts is not None and parts[3] == MANIFEST


def platform_of(path: str) -> str | None:
    parts = _parts(path)
    return parts[1] if parts else None


def model_dir(path: str) -> str | None:
    parts = _parts(path)
    return "/".join(parts[:3]) if parts else None


def table_files(files: dict[str, str]) -> dict[str, str]:
    return {path: text for path, text in files.items() if not is_manifest(path)}


def load_models(files: dict[str, str]) -> dict[str, dict]:
    return {path: yamlio.load(text) for path, text in table_files(files).items()}


def load_manifests(files: dict[str, str]) -> dict[str, dict]:
    return {model_dir(path): yamlio.load(text) for path, text in files.items() if is_manifest(path)}


def file_stem(platform: Platform, model: dict) -> str:
    return platform.file_stem.format(**model["physical"])
