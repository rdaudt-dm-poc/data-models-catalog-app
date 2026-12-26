import yaml

from tools import project_config as pc

GOOD = {
    "org": "example-org", "models_repo": "models", "app_repo": "app", "da_team": "data-architects",
    "features": {"ai_review": True, "erd_preview": True},
    "integrations": {"telegram": {"enabled": False}},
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
    bad = {**GOOD, "org": "", "models_repo": "a/b", "integrations": {"telegram": {"enabled": "yes"}},
           "people": {"carol": "owner", "dave": "project"}}
    text = "\n".join(pc.validate_project(bad))
    for key in ("org", "models_repo", "integrations.telegram.enabled", "people.carol", "no data architect"):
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


def _models_with(tmp_path, monkeypatch, people):
    write(tmp_path, {**GOOD, "people": people})
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))


def test_every_tool_takes_roles_from_the_models_repository(tmp_path, monkeypatch):
    from tools import activity, decisions, routing, session_status
    _models_with(tmp_path, monkeypatch, {"zed": "da", "yan": "project"})
    for load in (routing.load_people, decisions.load_people, activity.load_people):
        assert load() == {"zed": "da", "yan": "project"}
    assert session_status.is_da("zed") is True
    assert session_status.is_da("alice") is False  # listed only in the app's fallback file


def test_tools_fall_back_to_the_app_file_without_a_project_file(tmp_path, monkeypatch):
    from tools import activity, decisions, routing, session_status
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    for load in (routing.load_people, decisions.load_people, activity.load_people):
        assert load().get("alice") == "da"
    assert session_status.is_da("alice") is True


def test_example_is_valid_apart_from_placeholders():
    text = (pc.APP_ROOT / "config" / "project.example.yaml").read_text(encoding="utf-8")
    assert "your-org" in text and "your-da-login" in text
    data = yaml.safe_load(text.replace("your-org", "example-org").replace("your-da-login", "alice"))
    assert pc.validate_project(data) == []


def test_features_telegram_points_to_its_new_place():
    old = {**GOOD, "features": {"ai_review": True, "telegram": True}}
    assert any("features.telegram" in p and "integrations.telegram.enabled" in p for p in pc.validate_project(old))


def test_unknown_integration_and_bad_shapes_are_problems():
    for bad in ({"jira": {"enabled": True}}, {"telegram": True}, {"telegram": {}}, ["telegram"]):
        assert pc.validate_project({**GOOD, "integrations": bad}), bad
