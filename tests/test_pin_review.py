import pytest

from tools import paths
from tools.pin_review import MARKER, classify, render, review

OLD, NEW = "a" * 40, "b" * 40


def pin(sha, repo="o/app", tag="v1"):
    return f"repo: {repo}\nsha: {sha}\ntag: {tag}\n"


def compare(*names, behind=0, commits=1):
    return {"html_url": f"https://github.com/o/app/compare/{OLD[:7]}...{NEW[:7]}",
            "ahead_by": commits, "behind_by": behind, "total_commits": commits,
            "commits": [{"sha": "c" * 40, "commit": {"message": "Fix a thing\n\nlong body"}}] * commits,
            "files": [{"filename": name, "status": "modified"} for name in names]}


def fetcher(result):
    calls = []

    def fetch(repo, old, new):
        calls.append((repo, old, new))
        return result
    fetch.calls = calls
    return fetch


def test_the_files_that_change_what_is_enforced_or_who_decides_are_flagged():
    flagged = {name: classify(name)[1] for name in
               ["config/people.yaml", "standards/exceptions.yaml", "standards/rules.yaml",
                "standards/RULES.md", "schema/model.schema.json", "tools/review.py",
                "requirements.txt", "requirements-extract.txt"]}
    assert all(flagged.values()), flagged


def test_a_change_to_a_platform_is_flagged_and_named_in_plain_words():
    meaning, flagged = classify("platforms/sqlserver/schema.json")
    assert flagged is True
    assert meaning == "the platforms and what a model file may contain on each"


@pytest.mark.parametrize("name", ["tests/test_x.py", "docs/demo-script.md", "README.md",
                                  "lineage/lineage.json", "authoring/CLAUDE.md",
                                  "authoring/skills/model-change/SKILL.md"])
def test_other_files_are_listed_but_not_flagged(name):
    assert classify(name)[1] is False


def test_people_and_exceptions_are_named_in_plain_words():
    assert "who is a data architect" in classify("config/people.yaml")[0]
    assert "approved exceptions" in classify("standards/exceptions.yaml")[0]


def test_a_comment_names_both_versions_and_links_the_comparison():
    fetch = fetcher(compare("docs/x.md"))
    text = review(pin(OLD, tag="v1"), pin(NEW, tag="v2"), fetch)
    assert text.startswith(MARKER)
    assert OLD[:12] in text and NEW[:12] in text and "v1" in text and "v2" in text
    assert "compare/" in text
    assert fetch.calls == [("o/app", OLD, NEW)]


def test_flagged_files_come_first_and_the_comment_says_a_da_decides():
    text = review(pin(OLD), pin(NEW), fetcher(compare("docs/x.md", "config/people.yaml")))
    assert "Needs a close look" in text
    assert text.index("config/people.yaml") < text.index("docs/x.md")
    assert "data architect" in text.lower() and "decides" in text


def test_nothing_flagged_says_so():
    text = review(pin(OLD), pin(NEW), fetcher(compare("docs/x.md")))
    assert "Needs a close look" not in text and "no file that changes" in text.lower()


def test_the_commit_subjects_are_listed():
    text = review(pin(OLD), pin(NEW), fetcher(compare("docs/x.md", commits=2)))
    assert text.count("Fix a thing") == 2 and "long body" not in text


def test_a_full_page_of_files_is_reported_as_possibly_incomplete():
    names = [f"docs/{i}.md" for i in range(300)]
    assert "may be incomplete" in review(pin(OLD), pin(NEW), fetcher(compare(*names)))


def test_going_backwards_or_sideways_is_called_out():
    text = review(pin(OLD), pin(NEW), fetcher(compare("docs/x.md", behind=3)))
    assert "not a descendant" in text or "backwards" in text


def test_a_change_of_repository_cannot_be_compared_and_is_a_warning():
    fetch = fetcher(compare())
    text = review(pin(OLD, repo="o/app"), pin(NEW, repo="x/other"), fetch)
    assert "o/app" in text and "x/other" in text and "different repository" in text
    assert fetch.calls == []


def test_an_invalid_new_pin_is_reported_not_raised():
    text = review(pin(OLD), "repo: o/app\nsha: main\n", fetcher(compare()))
    assert "not valid" in text and "sha" in text


def test_only_the_tag_changing_is_not_a_new_app():
    fetch = fetcher(compare())
    text = review(pin(OLD, tag="v1"), pin(OLD, tag="v1.0"), fetch)
    assert "same app commit" in text and fetch.calls == []


def test_a_pin_added_for_the_first_time_has_no_old_version():
    text = review("", pin(NEW), fetcher(compare()))
    assert "first" in text and NEW[:12] in text


def test_parse_pin_text_matches_the_file_reader(tmp_path):
    (tmp_path / "app.pin").write_text(pin(OLD), encoding="utf-8")
    assert paths.parse_pin(pin(OLD)) == paths.read_pin(tmp_path / "app.pin")


def test_a_failed_comparison_is_reported_not_raised():
    def broken(repo, old, new):
        raise RuntimeError("HTTP 404")
    text = review(pin(OLD), pin(NEW), broken)
    assert "could not compare" in text and "HTTP 404" in text and NEW[:12] in text


def two_way(forward, backward):
    """GitHub lists no files when the head is behind the base: only the reverse comparison has them."""
    def fetch(repo, old, new):
        return forward if (old, new) == (OLD, NEW) else backward
    return fetch


def test_going_backwards_lists_what_leaves_the_app_and_flags_it():
    forward = {**compare(behind=2, commits=0), "files": []}
    backward = compare("tools/pin_review.py", "docs/x.md", commits=2)
    backward["files"][0]["status"] = "added"
    text = review(pin(OLD), pin(NEW), two_way(forward, backward))
    assert "Needs a close look" in text and "`tools/pin_review.py` (removed)" in text
    assert "No file that changes" not in text


def test_a_backwards_move_never_claims_that_nothing_changed_when_it_cannot_look():
    def fetch(repo, old, new):
        if (old, new) == (OLD, NEW):
            return {**compare(behind=2, commits=0), "files": []}
        raise RuntimeError("HTTP 404")
    text = review(pin(OLD), pin(NEW), fetch)
    assert "could not list the files" in text and "No file that changes" not in text
