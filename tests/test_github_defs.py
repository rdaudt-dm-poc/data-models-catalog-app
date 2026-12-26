from tools import github_defs as gd

TEMPLATE = {
    "name": "review-gate", "target": "branch", "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
    "bypass_actors": [{"actor_id": "{{da_team_id}}", "actor_type": "Team", "bypass_mode": "pull_request"}],
    "rules": [
        {"type": "pull_request", "parameters": {"required_approving_review_count": 1, "require_code_owner_review": True}},
        {"type": "required_status_checks", "parameters": {"required_status_checks": [
            {"context": "standards", "integration_id": "{{app_id}}"},
            {"context": "ai-review", "integration_id": "{{app_id}}"}]}},
    ],
}
CTX = {"da_team_id": 42, "app_id": 7}


def live(**over):
    base = gd.render_ruleset(TEMPLATE, CTX)
    base.update({"id": 1, "node_id": "x", "created_at": "t", "updated_at": "t", "source": "o/r",
                 "source_type": "Repository", "_links": {}, "current_user_can_bypass": "never"})
    base.update(over)
    return base


def test_placeholders_become_real_values_everywhere():
    out = gd.render_ruleset(TEMPLATE, CTX)
    assert out["bypass_actors"][0]["actor_id"] == 42  # a number, not "42"
    assert out["rules"][1]["parameters"]["required_status_checks"][0]["integration_id"] == 7
    assert "{{" not in str(out)


def test_unknown_placeholder_is_an_error():
    import pytest
    with pytest.raises(KeyError):
        gd.render_ruleset(TEMPLATE, {"da_team_id": 1})


def test_matching_ruleset_has_no_differences_despite_server_fields():
    assert gd.ruleset_diff(live(), gd.render_ruleset(TEMPLATE, CTX)) == []


def test_a_missing_required_check_is_named():
    got = live()
    got["rules"][1]["parameters"]["required_status_checks"].pop()
    diff = gd.ruleset_diff(got, gd.render_ruleset(TEMPLATE, CTX))
    assert any("ai-review" in d for d in diff)


def test_enforcement_and_bypass_differences_are_reported():
    got = live(enforcement="disabled", bypass_actors=[])
    text = " ".join(gd.ruleset_diff(got, gd.render_ruleset(TEMPLATE, CTX)))
    assert "enforcement" in text and "bypass" in text


def test_pull_request_parameter_difference_is_reported():
    got = live()
    got["rules"][0]["parameters"]["require_code_owner_review"] = False
    assert any("require_code_owner_review" in d for d in gd.ruleset_diff(got, gd.render_ruleset(TEMPLATE, CTX)))


def test_team_commands_add_each_member():
    cmds = gd.team_commands("example-org", "architects", ["alice", "carol"])
    assert cmds[0].startswith("gh api -X POST orgs/example-org/teams") and "name=architects" in cmds[0]
    assert "gh api -X PUT orgs/example-org/teams/architects/memberships/alice -f role=member" in cmds
    assert "gh api -X PUT orgs/example-org/teams/architects/memberships/carol -f role=member" in cmds


def test_parameters_github_adds_by_default_are_ignored():
    got = live()
    got["rules"][0]["parameters"]["allowed_merge_methods"] = ["merge", "squash"]
    got["rules"][0]["parameters"]["required_reviewers"] = []
    assert gd.ruleset_diff(got, gd.render_ruleset(TEMPLATE, CTX)) == []
