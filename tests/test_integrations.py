import yaml

from tools import integrations as ig

PROJECT = {"org": "o", "models_repo": "m", "app_repo": "a", "da_team": "t", "people": {"x": "da"}}


def write(root, **extra):
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "project.yaml").write_text(yaml.safe_dump({**PROJECT, **extra}), encoding="utf-8")


def test_on_only_for_a_literal_true(tmp_path):
    write(tmp_path, integrations={"telegram": {"enabled": True}})
    assert ig.integration_enabled("telegram", tmp_path) is True


def test_everything_else_is_off(tmp_path):
    for value in (False, "true", "yes", 1, None):
        write(tmp_path, integrations={"telegram": {"enabled": value}})
        assert ig.integration_enabled("telegram", tmp_path) is False, value
    for odd in (None, [], "on", {"telegram": True}, {"telegram": None}, {"telegram": {}}):
        write(tmp_path, integrations=odd)
        assert ig.integration_enabled("telegram", tmp_path) is False, odd


def test_missing_project_file_or_section_is_off(tmp_path):
    assert ig.integration_enabled("telegram", tmp_path) is False
    write(tmp_path)
    assert ig.integration_enabled("telegram", tmp_path) is False


def test_unknown_name_is_off_even_if_listed(tmp_path):
    write(tmp_path, integrations={"jira": {"enabled": True}})
    assert ig.integration_enabled("jira", tmp_path) is False


def test_registry_entries_are_complete():
    for name, spec in ig.INTEGRATIONS.items():
        assert spec.label and spec.secrets and spec.workflows, name
