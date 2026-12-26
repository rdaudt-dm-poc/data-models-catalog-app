import yaml
import pytest

from tools import configure as cf
from tools import project_config as pc

PIN = """# The app.
repo: old-org/old-app
sha: c1d434d99867f87ec14bf37f46615c751edaef31
tag: v0.9.0
"""


def answers(**over):
    base = dict(org="Example-Org", models_repo="models", app_repo="app", da_team="architects",
                first_da="Alice", features={"ai_review": True, "erd_preview": True, "telegram": False},
                people={"Bob": "project"})
    base.update(over)
    return cf.Answers(**base)


def models_dir(tmp_path, pin=PIN):
    (tmp_path / "app.pin").write_text(pin, encoding="utf-8")
    return tmp_path


def test_rendered_project_round_trips_and_is_valid(tmp_path):
    text = cf.render_project(answers())
    data = yaml.safe_load(text)
    assert pc.validate_project(data) == []
    assert data["org"] == "Example-Org"
    assert data["people"] == {"alice": "da", "bob": "project"}


def test_codeowners_names_the_team():
    assert cf.render_codeowners(answers()) == "* @Example-Org/architects\n"


def test_render_pin_changes_only_the_repo_line():
    out = cf.render_pin(PIN, answers())
    assert out == PIN.replace("old-org/old-app", "Example-Org/app")


def test_render_pin_without_repo_line_is_an_error():
    with pytest.raises(ValueError):
        cf.render_pin("sha: " + "a" * 40 + "\n", answers())


def test_plan_applied_twice_has_no_diff(tmp_path):
    models = models_dir(tmp_path)
    first = cf.plan(answers(), models)
    assert set(first) == {"config/project.yaml", ".github/CODEOWNERS", "app.pin"}
    assert cf.diff(first, models) != ""
    for rel, text in first.items():
        path = models / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    assert cf.diff(cf.plan(answers(), models), models) == ""


def test_plan_without_a_pin_file_leaves_it_out(tmp_path):
    assert "app.pin" not in cf.plan(answers(), tmp_path)
