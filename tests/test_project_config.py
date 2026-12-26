import yaml

from tools import project_config as pc

GOOD = {
    "org": "example-org", "models_repo": "models", "app_repo": "app", "da_team": "data-architects",
    "features": {"ai_review": True, "erd_preview": True, "telegram": False},
    "people": {"alice": "da", "bob": "project"},
}


def write(root, data):
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "project.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


def test_valid_file_has_no_problems_and_is_read(tmp_path):
    write(tmp_path, GOOD)
    assert pc.validate_project(pc.load_project(tmp_path)) == []
    assert pc.people(tmp_path) == {"alice": "da", "bob": "project"}
    assert pc.da_logins(tmp_path) == ["alice"]


def test_problems_name_the_key():
    bad = {**GOOD, "org": "", "models_repo": "a/b", "features": {"telegram": "yes"},
           "people": {"carol": "owner", "dave": "project"}}
    text = "\n".join(pc.validate_project(bad))
    for key in ("org", "models_repo", "features.telegram", "people.carol", "no data architect"):
        assert key in text, key


def test_duplicate_login_in_different_case_is_a_problem():
    bad = {**GOOD, "people": {"Alice": "da", "alice": "project"}}
    assert any("twice" in p for p in pc.validate_project(bad))


def test_logins_are_case_insensitive(tmp_path):
    write(tmp_path, {**GOOD, "people": {"Alice": "da"}})
    assert pc.is_da("ALICE", tmp_path) is True
    assert pc.people(tmp_path) == {"alice": "da"}


def test_absent_file_falls_back_to_the_app_people_file(tmp_path):
    assert pc.load_project(tmp_path) == {}
    app = yaml.safe_load(pc.FALLBACK.read_text(encoding="utf-8"))
    assert pc.people(tmp_path) == {k.lower(): v for k, v in app.items()}


def test_unknown_or_missing_login_is_not_a_da(tmp_path):
    write(tmp_path, GOOD)
    assert pc.is_da(None, tmp_path) is False
    assert pc.is_da("stranger", tmp_path) is False
    assert pc.is_da("bob", tmp_path) is False


def test_models_root_default(tmp_path, monkeypatch):
    write(tmp_path, GOOD)
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    assert pc.is_da("alice") is True
