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
                first_da="Alice", features={"ai_review": True, "erd_preview": True},
                integrations={"telegram": {"enabled": False}},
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


ANSWERS_FILE = {
    "org": "example-org", "models_repo": "models", "app_repo": "app", "da_team": "architects",
    "first_da": "alice", "integrations": {"telegram": {"enabled": False}}, "people": {"bob": "project"},
}


def answers_file(tmp_path, **over):
    path = tmp_path / "answers.yaml"
    path.write_text(yaml.safe_dump({**ANSWERS_FILE, **over}), encoding="utf-8")
    return str(path)


def run(tmp_path, *args, ask=None):
    return cf.main(["--models", str(tmp_path / "m"), *args], ask=ask)


@pytest.fixture
def m(tmp_path):
    (tmp_path / "m").mkdir()
    models_dir(tmp_path / "m")
    return tmp_path


def test_writes_the_three_files(m):
    assert run(m, "--answers", answers_file(m)) == 0
    root = m / "m"
    assert pc.validate_project(yaml.safe_load((root / "config/project.yaml").read_text())) == []
    assert (root / ".github/CODEOWNERS").read_text() == "* @example-org/architects\n"
    assert "repo: example-org/app" in (root / "app.pin").read_text()


def test_second_identical_run_changes_nothing(m, capsys):
    run(m, "--answers", answers_file(m))
    before = {p: p.read_text() for p in (m / "m").rglob("*") if p.is_file()}
    assert run(m, "--answers", answers_file(m)) == 0
    assert {p: p.read_text() for p in (m / "m").rglob("*") if p.is_file()} == before
    assert "nothing to change" in capsys.readouterr().out.lower()


def test_different_values_are_refused_without_force(m, capsys):
    run(m, "--answers", answers_file(m))
    assert run(m, "--answers", answers_file(m, org="other-org")) == 1
    assert "other-org" in capsys.readouterr().out  # the diff is shown
    assert "example-org" in (m / "m" / "config/project.yaml").read_text()
    assert run(m, "--answers", answers_file(m, org="other-org"), "--force") == 0
    assert "other-org" in (m / "m" / "config/project.yaml").read_text()


def test_invalid_answers_name_the_field(m, capsys):
    assert run(m, "--answers", answers_file(m, org="")) == 2
    assert run(m, "--answers", answers_file(m, da_team="a/b")) == 2
    err = capsys.readouterr().err
    assert "org" in err and "da_team" in err


def test_interactive_mode_gives_the_same_files(m):
    scripted = {"org": "example-org", "models repository": "models", "app repository": "app",
                "data architect team": "architects", "first data architect": "alice",
                "telegram": "n"}

    def ask(question, default):
        for key, value in scripted.items():
            if key in question.lower():
                return value
        return default or ""

    assert run(m, ask=ask) == 0
    data = yaml.safe_load((m / "m" / "config/project.yaml").read_text())
    assert data["org"] == "example-org" and data["people"] == {"alice": "da"}
    assert data["integrations"]["telegram"] == {"enabled": False}


def configured(tmp_path, **over):
    root = tmp_path / "m"
    root.mkdir(exist_ok=True)
    models_dir(root)
    cf.main(["--models", str(root), "--answers", answers_file(tmp_path, **over)])
    return root


def levels(findings):
    return {(f.level, f.where) for f in findings}


def test_clean_deployment_has_no_errors(tmp_path):
    root = configured(tmp_path)
    found = cf.check_files(root)
    assert [f for f in found if f.level in ("error", "warning")] == []
    assert any(f.level == "ok" for f in found)


def test_missing_project_file_is_an_error_with_a_fix(tmp_path):
    root = tmp_path / "m"
    root.mkdir()
    found = cf.check_files(root)
    err = [f for f in found if f.level == "error"]
    assert err and "scripts/configure" in err[0].fix


def test_placeholders_left_are_an_error(tmp_path):
    root = configured(tmp_path)
    path = root / "config/project.yaml"
    path.write_text(path.read_text().replace("example-org", "your-org"), encoding="utf-8")
    assert any("placeholder" in f.message for f in cf.check_files(root) if f.level == "error")


def test_invalid_values_are_reported(tmp_path):
    root = configured(tmp_path)
    path = root / "config/project.yaml"
    path.write_text(path.read_text().replace("alice: da", "alice: owner"), encoding="utf-8")
    assert any("alice" in f.message for f in cf.check_files(root) if f.level == "error")


def test_codeowners_must_name_the_configured_team(tmp_path):
    root = configured(tmp_path)
    (root / ".github/CODEOWNERS").write_text("* @example-org/someone-else\n", encoding="utf-8")
    err = [f for f in cf.check_files(root) if f.level == "error" and f.where == ".github/CODEOWNERS"]
    assert err and "@example-org/architects" in err[0].message


def test_pin_pointing_elsewhere_is_only_a_warning(tmp_path):
    root = configured(tmp_path)
    (root / "app.pin").write_text(PIN, encoding="utf-8")
    found = cf.check_files(root)
    assert any(f.level == "warning" and f.where == "app.pin" for f in found)
    assert not any(f.level == "error" for f in found)


def test_telegram_without_its_workflows_is_a_warning(tmp_path):
    root = configured(tmp_path, integrations={"telegram": {"enabled": True}})
    messages = [f.message for f in cf.check_files(root) if f.level == "warning"]
    assert any("notify-pr" in m for m in messages) and any("notify-review" in m for m in messages)


def test_disabled_integration_needs_no_workflows_or_secrets(tmp_path):
    root = configured(tmp_path)
    assert [f for f in cf.check_files(root) if f.level == "warning"] == []
    found = cf.check_github(root, gh(healthy()))
    assert not any("TELEGRAM" in f.message for f in found)


def test_interactive_answer_enables_an_integration(tmp_path):
    root = tmp_path / "m"
    root.mkdir()
    models_dir(root)
    scripted = {"organization": "example-org", "models repository": "models", "app repository": "app",
                "data architect team": "architects", "first data architect": "alice", "telegram": "y"}
    ask = lambda q, d: next((v for k, v in scripted.items() if k in q.lower()), d or "")
    assert cf.main(["--models", str(root)], ask=ask) == 0
    assert yaml.safe_load((root / "config/project.yaml").read_text())["integrations"]["telegram"]["enabled"] is True


def test_check_flag_prints_findings_and_sets_the_exit_code(tmp_path, capsys):
    bad = tmp_path / "bad"
    bad.mkdir()
    assert cf.main(["--check", "--no-github", "--models", str(bad)]) == 1
    out = capsys.readouterr().out
    assert "error" in out and "fix:" in out
    good = configured(tmp_path)
    assert cf.main(["--check", "--no-github", "--models", str(good)]) == 0


# ---- GitHub side, with a scripted gh ----
import json
import subprocess


def gh(table):
    """A fake gh: table maps the argument tuple to (returncode, stdout); unknown calls fail."""
    calls = []

    def run(args):
        calls.append(tuple(args))
        rc, out = table.get(tuple(args), (1, ""))
        return subprocess.CompletedProcess(args, rc, out, "")
    run.calls = calls
    return run


def healthy(over=None):
    t = {
        ("gh", "auth", "status"): (0, ""),
        ("gh", "api", "orgs/example-org"): (0, "{}"),
        ("gh", "api", "repos/example-org/models"): (0, "{}"),
        ("gh", "api", "repos/example-org/app"): (0, "{}"),
        ("gh", "api", "orgs/example-org/teams/architects"): (0, "{}"),
        ("gh", "api", "repos/example-org/models/environments/trusted"): (0, "{}"),
        ("gh", "api", "orgs/example-org/teams/architects/members", "--jq", ".[].login"): (0, "alice\n"),
        ("gh", "variable", "list", "-R", "example-org/models", "--json", "name"):
            (0, json.dumps([{"name": "APP_CLIENT_ID"}, {"name": "APP_SLUG"}])),
        ("gh", "secret", "list", "-R", "example-org/models", "--json", "name"):
            (0, json.dumps([{"name": "APP_PRIVATE_KEY"}, {"name": "ANTHROPIC_API_KEY"}])),
    }
    t.update(over or {})
    return t


def test_signed_out_gh_skips_the_github_checks(tmp_path):
    root = configured(tmp_path)
    found = cf.check_github(root, gh({}))
    assert [f.level for f in found] == ["warning"]
    assert "skipped" in found[0].message


def test_everything_present_gives_only_ok(tmp_path):
    root = configured(tmp_path)
    found = cf.check_github(root, gh(healthy()))
    assert not [f for f in found if f.level == "error"]
    assert [f.where for f in found if f.level == "warning"] == [cf.RULESET_DIR]  # no definitions in this fixture


def test_missing_team_member_secret_and_variable_each_have_a_fix(tmp_path):
    root = configured(tmp_path)
    table = healthy({
        ("gh", "api", "orgs/example-org/teams/architects/members", "--jq", ".[].login"): (0, "someone\n"),
        ("gh", "variable", "list", "-R", "example-org/models", "--json", "name"): (0, "[]"),
        ("gh", "secret", "list", "-R", "example-org/models", "--json", "name"): (0, json.dumps([{"name": "APP_PRIVATE_KEY"}])),
    })
    found = [f for f in cf.check_github(root, gh(table)) if f.level == "error"]
    fixes = " ".join(f.fix or "" for f in found)
    assert "memberships/alice" in fixes
    assert "gh variable set APP_CLIENT_ID -R example-org/models" in fixes
    assert "gh variable set APP_SLUG -R example-org/models" in fixes
    assert "gh secret set ANTHROPIC_API_KEY -R example-org/models" in fixes
    assert "APP_PRIVATE_KEY" not in fixes


def test_missing_team_has_a_create_command(tmp_path):
    root = configured(tmp_path)
    table = healthy()
    del table[("gh", "api", "orgs/example-org/teams/architects")]
    found = [f for f in cf.check_github(root, gh(table)) if f.level == "error"]
    assert any("orgs/example-org/teams" in (f.fix or "") and "name=architects" in (f.fix or "") for f in found)


def test_telegram_secrets_are_required_only_when_enabled(tmp_path):
    root = configured(tmp_path, integrations={"telegram": {"enabled": True}})
    (root / ".github/workflows").mkdir(parents=True)
    (root / ".github/workflows/notify-pr.yml").write_text("name: notify-pr\n", encoding="utf-8")
    found = [f for f in cf.check_github(root, gh(healthy())) if f.level == "error"]
    text = " ".join(f.message for f in found if "secret" in f.message)
    assert all(name in text for name in ("TELEGRAM_BOT_TOKEN", "CHAT_DA", "CHAT_MEMBER"))


def test_no_value_ever_appears_in_a_fix(tmp_path):
    root = configured(tmp_path)
    table = healthy({("gh", "secret", "list", "-R", "example-org/models", "--json", "name"): (0, "[]")})
    for f in cf.check_github(root, gh(table)):
        assert "--body" not in (f.fix or "") and "-b " not in (f.fix or "")


def test_check_github_never_writes(tmp_path):
    root = configured(tmp_path)
    run = gh(healthy())
    cf.check_github(root, run)
    for c in run.calls:
        assert "-X" not in c
        assert c[1] not in ("secret", "variable") or c[2] == "list"


# ---- rulesets ----
from tests.test_github_defs import TEMPLATE as RULESET_TEMPLATE


def with_rulesets(root, table, live_override=None):
    d = root / ".github/rulesets"
    d.mkdir(parents=True)
    (d / "review-gate.json").write_text(json.dumps(RULESET_TEMPLATE), encoding="utf-8")
    from tools import github_defs as gd
    live = gd.render_ruleset(RULESET_TEMPLATE, {"da_team_id": 42, "app_id": 7})
    live.update({"id": 99, **(live_override or {})})
    table.update({
        ("gh", "api", "orgs/example-org/teams/architects", "--jq", ".id"): (0, "42\n"),
        ("gh", "variable", "get", "APP_SLUG", "-R", "example-org/models"): (0, "the-app\n"),
        ("gh", "api", "apps/the-app", "--jq", ".id"): (0, "7\n"),
        ("gh", "api", "repos/example-org/models/rulesets"): (0, json.dumps([{"id": 99, "name": "review-gate"}])),
        ("gh", "api", "repos/example-org/models/rulesets/99"): (0, json.dumps(live)),
    })
    return table


def test_matching_ruleset_is_ok(tmp_path):
    root = configured(tmp_path)
    found = cf.check_github(root, gh(with_rulesets(root, healthy())))
    assert {f.level for f in found} == {"ok"}
    assert any("review-gate" in f.where for f in found)


def test_differing_ruleset_is_an_error_with_the_difference(tmp_path):
    root = configured(tmp_path)
    table = with_rulesets(root, healthy(), {"enforcement": "disabled"})
    err = [f for f in cf.check_github(root, gh(table)) if f.level == "error"]
    assert err and "enforcement" in err[0].message
    assert "gh api -X PUT repos/example-org/models/rulesets/99" in err[0].fix


def test_missing_ruleset_is_an_error_with_a_create_command(tmp_path):
    root = configured(tmp_path)
    table = with_rulesets(root, healthy())
    table[("gh", "api", "repos/example-org/models/rulesets")] = (0, "[]")
    err = [f for f in cf.check_github(root, gh(table)) if f.level == "error"]
    assert err and "gh api -X POST repos/example-org/models/rulesets --input" in err[0].fix


def test_render_rulesets_writes_files_with_real_ids(tmp_path):
    root = configured(tmp_path)
    table = with_rulesets(root, healthy())
    out = tmp_path / "rendered"
    paths = cf.render_rulesets(root, gh(table), out)
    data = json.loads(paths[0].read_text())
    assert data["bypass_actors"][0]["actor_id"] == 42


def test_keys_held_in_the_trusted_environment_count_as_set(tmp_path):
    root = configured(tmp_path)
    table = healthy({
        ("gh", "secret", "list", "-R", "example-org/models", "--json", "name"): (0, "[]"),
        ("gh", "secret", "list", "-R", "example-org/models", "--env", "trusted", "--json", "name"):
            (0, json.dumps([{"name": "APP_PRIVATE_KEY"}, {"name": "ANTHROPIC_API_KEY"}])),
    })
    assert not [f for f in cf.check_github(root, gh(table)) if f.level == "error"]


def test_a_missing_environment_is_an_error_with_a_create_command(tmp_path):
    root = configured(tmp_path)
    table = healthy({("gh", "api", "repos/example-org/models/environments/trusted"): (1, "")})
    err = [f for f in cf.check_github(root, gh(table)) if f.level == "error"]
    assert err and "environments/trusted" in err[0].fix


def test_a_missing_secret_names_the_environment_in_its_fix(tmp_path):
    root = configured(tmp_path)
    table = healthy({("gh", "secret", "list", "-R", "example-org/models", "--json", "name"): (0, "[]")})
    err = [f for f in cf.check_github(root, gh(table)) if "ANTHROPIC_API_KEY" in f.message]
    assert err and "--env trusted" in err[0].fix
