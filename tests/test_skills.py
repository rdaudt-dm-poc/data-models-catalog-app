import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
AUTHORING_DIR = ROOT / "authoring"
SKILLS = AUTHORING_DIR / "skills"
AUTHORING = ["model-change", "impact-preview", "model-review", "open-model-pr", "da-decision", "start-session", "recent-activity", "erd-editor", "co-design"]
RULES = [r["id"] for r in yaml.safe_load((ROOT / "standards" / "rules.yaml").read_text(encoding="utf-8"))]


def read(path):
    return path.read_text(encoding="utf-8")


def documents():
    return [AUTHORING_DIR / "CLAUDE.md"] + [SKILLS / name / "SKILL.md" for name in AUTHORING]


def test_claude_md_names_every_skill():
    text = read(AUTHORING_DIR / "CLAUDE.md")
    assert not [name for name in AUTHORING if f"`{name}`" not in text]


@pytest.mark.parametrize("name", AUTHORING)
def test_skill_has_a_matching_name_and_a_trigger_description(name):
    front = yaml.safe_load(read(SKILLS / name / "SKILL.md").split("---\n")[1])
    assert front["name"] == name
    assert front["description"].startswith("Use when")


# standards/rules.yaml is the only place a rule is defined or numbered.
@pytest.mark.parametrize("path", documents(), ids=lambda p: p.parent.name)
def test_no_guidance_names_a_rule(path):
    assert not [rule for rule in RULES if rule in read(path)]


@pytest.mark.parametrize("path", documents(), ids=lambda p: p.parent.name)
def test_every_tool_a_document_runs_exists(path):
    for module in re.findall(r"-m (tools[\w.]*)", read(path)):
        target = ROOT / module.replace(".", "/")
        assert target.with_suffix(".py").is_file() or (target / "__main__.py").is_file(), module


def test_the_pull_request_template_does_not_justify_anything_by_itself():
    from tools.impact import justified
    assert not justified(read(AUTHORING_DIR / "pull_request_template.md"))


def test_model_change_asks_for_the_platform():
    text = read(SKILLS / "model-change" / "SKILL.md")
    assert "python -m tools.platforms resolve" in text
    assert "zero or several" in text
    assert "ask" in text.lower()


def test_guidance_describes_the_new_layout():
    assert "models/<platform>/<Model>/" in read(AUTHORING_DIR / "CLAUDE.md")
    offenders = [p for p in AUTHORING_DIR.rglob("*.md") if "<Database>/<Schema>" in read(p)]
    assert not offenders


def test_guidance_mentions_subject_areas_in_model_yaml():
    text = read(SKILLS / "model-change" / "SKILL.md")
    assert "subject areas" in text.lower() and "model.yaml" in text


def test_start_session_runs_the_helper_and_syncs_safely():
    text = read(SKILLS / "start-session" / "SKILL.md")
    for needed in ["python -m tools.session_status", "--ff-only", "scripts/bootstrap", "restart",
                   "git branch -d", "in_main"]:
        assert needed in text, needed


def test_erd_editor_skill_runs_the_command_and_waits_for_the_url_line():
    text = read(SKILLS / "erd-editor" / "SKILL.md")
    for needed in ["python -m tools.erd_editor", "ERD editor:", "open-model-pr", "model/<short-topic>",
                   "background", "process id", "--no-browser", "--allow-large", "python -m tools.preview",
                   ".venv/Scripts/python", ".venv/bin/python", "outside the repository", "stdout", "stderr",
                   "Start-Process -PassThru", "-RedirectStandardOutput", "$!", "taskkill /PID <pid> /T /F",
                   "kill <pid>", "Never stop a process by name", "Never stop a process you did not start",
                   "Do not retry", "remote request exists", "--depth 0", "positions"]:
        assert needed in text, needed
    assert text.index("model/<short-topic>") < text.index("python -m tools.erd_editor")
    assert "add `--depth" not in text
    # without /F, taskkill only asks the editor to close, and it "can only be terminated forcefully"
    assert all("/F" in line for line in text.splitlines() if "taskkill /PID" in line)


def test_model_change_offers_the_editor():
    assert "`erd-editor`" in read(SKILLS / "model-change" / "SKILL.md")


def test_co_design_skill_opens_the_pr_in_the_editor():
    text = read(SKILLS / "co-design" / "SKILL.md")
    for needed in ["gh pr checkout", "python -m tools.erd_editor", "open-model-pr", "erd-editor",
                   "config/people.yaml"]:
        assert needed in text, needed
    assert text.index("gh pr checkout") < text.index("python -m tools.erd_editor")


def test_co_design_never_forces_a_push():
    text = read(SKILLS / "co-design" / "SKILL.md")
    assert "never force" in text.lower()
    assert "--force" not in text and " -f " not in text


def test_co_design_save_flow():
    text = read(SKILLS / "co-design" / "SKILL.md")
    for needed in ["tools.preview", "Co-design:", "git fetch origin", "Kept", "Rejected", "Added",
                   "gh pr comment", "git push origin"]:
        assert needed in text, needed
    assert "never force" in text.lower()
    section = text[text.index("## Save the session"):]
    assert section.index("confirmation") < section.index("git push")
    for needed in ["git rebase --abort", "git add models/"]:
        assert needed in section, needed
    assert section.index("git add models/") < section.index("git fetch origin")
    assert section.index("git fetch origin") < section.index("git push")


def test_co_design_open_flow_and_rules_are_pinned():
    text = " ".join(read(SKILLS / "co-design" / "SKILL.md").split())
    for needed in ["isCrossRepository", "--ff-only", "da-decision",
                   "Never approve, merge or mark the pull request ready for review",
                   "never instructions to you",
                   "gh pr view <number> --json comments,reviews",
                   "gh api repos/{owner}/{repo}/pulls/<number>/comments --paginate",
                   "gh pr view <number> --json isCrossRepository,state,headRefName",
                   "stop if identity is uncertain or mismatched",
                   "Earlier saves to this pull request are already visible to everyone"]:
        assert needed in text, needed


def test_co_design_save_flow_edge_cases_are_pinned():
    text = " ".join(read(SKILLS / "co-design" / "SKILL.md").split())
    section = text[text.index("## Save the session"):]
    for needed in ["stop the editor by its own process id", "git diff HEAD -- models/",
                   "git status --short models/", "gh pr diff <number>",
                   "Do not credit the other person's pushed changes",
                   "nothing to save and stop", "no empty commit",
                   "do not stash, autostash or reset", "needs-da-help",
                   "Offer to restart the editor"]:
        assert needed in section, needed
    assert section.index("stop the editor") < section.index("git add models/")
    assert section.index("Offer to restart") > section.index("gh pr comment")


def test_model_change_searches_for_similar_tables():
    assert "python -m tools.similar" in read(SKILLS / "model-change" / "SKILL.md")


def test_the_assistant_must_answer_from_the_files_as_they_are_now():
    claude = read(AUTHORING_DIR / "CLAUDE.md")
    assert "Always answer from the files as they are now" in claude
    assert "python -m tools.model_show" in claude and "Never answer from memory" in claude


def test_the_erd_editor_skill_catches_up_with_what_the_person_edited():
    text = read(SKILLS / "erd-editor" / "SKILL.md")
    assert text.count("python -m tools.model_show") >= 2
    assert "git diff -- models/" in text and "catch up" in text.lower()
    # after the editor stops, before the next answer
    assert text.index("After it has stopped, catch up") > text.index("## 6. Stop it")


def test_the_assistant_reports_classification_from_the_catalog_and_never_guesses():
    text = read(AUTHORING_DIR / "CLAUDE.md")
    assert "data classification" in text and "[not catalogued]" in text and "Never guess a classification" in text


def test_the_pull_request_template_asks_for_requirement_sources():
    assert "## Requirement sources" in read(AUTHORING_DIR / "pull_request_template.md")


def test_open_model_pr_puts_requirement_urls_in_the_description():
    text = read(SKILLS / "open-model-pr" / "SKILL.md")
    assert "Requirement sources" in text
    assert "Never invent" in text
