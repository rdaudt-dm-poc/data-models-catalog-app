from datetime import datetime, timedelta, timezone

import pytest

from tools import activity

UTC = timezone.utc
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


# --- times and the window

def test_naive_time_is_rejected():
    with pytest.raises(ValueError):
        activity.parse_time("2026-12-10T09:00:00")


def test_unparseable_time_is_rejected():
    with pytest.raises(ValueError):
        activity.parse_time("yesterday")


def test_offsets_normalise_to_utc():
    assert activity.parse_time("2026-12-10T09:00:00-03:00") == activity.parse_time("2026-12-10T12:00:00Z")
    assert activity.parse_time("2026-12-10T09:00:00-03:00").utcoffset() == timedelta(0)


def test_last_look_round_trips(tmp_path):
    path = tmp_path / "look"
    when = datetime(2026, 12, 9, 8, 30, tzinfo=UTC)
    activity.write_last_look(path, when)
    assert activity.read_last_look(path) == when


@pytest.mark.parametrize("content", [None, "", "garbage", "2026-12-09T08:30:00"])
def test_corrupt_or_missing_last_look_is_none(tmp_path, content):
    path = tmp_path / "look"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert activity.read_last_look(path) is None


def test_default_window_uses_last_look():
    look = NOW - timedelta(days=2)
    w = activity.resolve_window(None, None, True, look, NOW)
    assert w == {"since": look.isoformat(), "until": NOW.isoformat(), "source": "last-look", "first_run": False}


def test_first_run_falls_back_24_hours():
    w = activity.resolve_window(None, None, True, None, NOW)
    assert w["first_run"] is True
    assert w["since"] == (NOW - timedelta(hours=24)).isoformat()


def test_explicit_window_ignores_last_look():
    w = activity.resolve_window("2026-12-10T00:00:00Z", None, False, NOW - timedelta(days=9), NOW)
    assert w["source"] == "explicit"
    assert w["since"] == "2026-12-10T00:00:00+00:00"
    assert w["until"] == NOW.isoformat()
    assert w["first_run"] is False


# --- the entries

SINCE = datetime(2026, 12, 10, tzinfo=UTC)
UNTIL = datetime(2026, 12, 11, tzinfo=UTC)


def pr(number=1, **kw):
    base = {"number": number, "title": f"PR {number}", "author": "dev", "state": "open", "merged": False,
            "created_at": "2026-12-01T00:00:00Z", "closed_at": None, "url": f"https://x/pull/{number}",
            "commits": [], "comments": [], "reviews": [], "checks": []}
    return {**base, **kw}


def commit(time, author="dev"):
    return {"author": author, "time": time}


def comment(time, author="dev", is_bot=False, is_decision=False):
    return {"author": author, "is_bot": is_bot, "is_decision": is_decision, "time": time, "url": f"https://x/c/{time}"}


def check(name="ai-review", conclusion="success", title="Compliant", app_id=activity.AI_REVIEW_APP_ID,
          time="2026-12-10T12:00:00Z"):
    return {"name": name, "app_id": app_id, "conclusion": conclusion, "title": title, "time": time}


def entries(*prs):
    return activity.build_entries(list(prs), SINCE, UNTIL)


def kinds(result):
    return [e["kind"] for e in result]


def test_opening_inside_the_window_is_an_entry():
    result = entries(pr(created_at="2026-12-10T08:00:00Z"))
    assert kinds(result) == ["opened"]
    assert result[0]["actor"] == "dev" and result[0]["pr"] == 1 and result[0]["url"] == "https://x/pull/1"


def test_commits_within_ten_minutes_group_into_one_push():
    commits = [commit("2026-12-10T09:00:00Z"), commit("2026-12-10T09:02:00Z"), commit("2026-12-10T09:04:00Z"),
               commit("2026-12-10T10:30:00Z")]
    result = entries(pr(commits=commits))
    assert kinds(result) == ["pushed", "pushed"]
    assert "3" in result[0]["text"] and "1" in result[1]["text"]


def test_window_start_is_inclusive_and_end_exclusive():
    result = entries(pr(comments=[comment("2026-12-10T00:00:00Z"), comment("2026-12-11T00:00:00Z"),
                                  comment("2026-12-09T23:59:59Z")]))
    assert [e["time"] for e in result] == ["2026-12-10T00:00:00+00:00"]


def test_pr_without_activity_is_absent():
    assert entries(pr(), pr(2, comments=[comment("2026-12-05T00:00:00Z")])) == []


def test_bot_comments_are_dropped_and_decision_comments_are_decisions():
    result = entries(pr(comments=[comment("2026-12-10T01:00:00Z", author="app", is_bot=True),
                                  comment("2026-12-10T02:00:00Z", author="boss", is_decision=True),
                                  comment("2026-12-10T03:00:00Z")]))
    assert kinds(result) == ["decision", "commented"]


def test_reviews_are_entries_with_their_state():
    review = {"author": "boss", "state": "APPROVED", "time": "2026-12-10T05:00:00Z", "url": "https://x/r"}
    result = entries(pr(reviews=[review]))
    assert kinds(result) == ["reviewed"] and "approved" in result[0]["text"].lower()


@pytest.mark.parametrize("conclusion", ["success", "failure"])
def test_ai_review_pass_and_fail_are_entries(conclusion):
    assert kinds(entries(pr(checks=[check(conclusion=conclusion)]))) == ["ai_review"]


@pytest.mark.parametrize("title", sorted(activity.QUIET_AI_TITLES))
def test_quiet_ai_review_titles_are_not_entries(title):
    assert entries(pr(checks=[check(conclusion="failure", title=title)])) == []


def test_ai_review_from_another_app_is_not_an_ai_review():
    assert entries(pr(checks=[check(app_id=1)])) == []


def test_other_failed_check_is_check_failed_and_passing_one_is_silent():
    result = entries(pr(checks=[check(name="model-schema", conclusion="failure", title="Bad"),
                                check(name="standards", conclusion="success")]))
    assert kinds(result) == ["check_failed"] and "model-schema" in result[0]["text"]


def test_null_author_is_ghost():
    result = entries(pr(comments=[comment("2026-12-10T01:00:00Z", author=None)]))
    assert result[0]["actor"] == "ghost"


def test_merged_and_dropped_are_distinguished():
    merged = pr(1, state="closed", merged=True, closed_at="2026-12-10T04:00:00Z")
    dropped = pr(2, state="closed", merged=False, closed_at="2026-12-10T05:00:00Z")
    assert kinds(entries(merged, dropped)) == ["merged", "closed_unmerged"]


def test_order_is_oldest_first_within_a_pr_and_latest_pr_last():
    late = pr(1, comments=[comment("2026-12-10T20:00:00Z")])
    early = pr(2, comments=[comment("2026-12-10T07:00:00Z"), comment("2026-12-10T06:00:00Z")])
    result = entries(late, early)
    assert [(e["pr"], e["time"][11:16]) for e in result] == [(2, "06:00"), (2, "07:00"), (1, "20:00")]


def test_mixed_offsets_order_correctly():
    # 08:00-03:00 is 11:00Z, after 10:00Z
    result = entries(pr(comments=[comment("2026-12-10T08:00:00-03:00"), comment("2026-12-10T10:00:00Z")]))
    assert [e["time"][11:16] for e in result] == ["10:00", "11:00"]


# --- waiting on the DA

DA = {"boss"}


def review(time, author="boss", state="COMMENTED"):
    return {"author": author, "state": state, "time": time, "url": "https://x/r"}


def waiting(*prs):
    return activity.waiting_on_da(list(prs), DA)


def test_new_pr_with_no_da_activity_is_waiting():
    result = waiting(pr(created_at="2026-12-05T00:00:00Z"))
    assert result == [{"pr": 1, "title": "PR 1", "url": "https://x/pull/1", "since": "2026-12-05T00:00:00+00:00"}]


def test_da_review_after_last_push_clears_it():
    assert waiting(pr(commits=[commit("2026-12-05T00:00:00Z")], reviews=[review("2026-12-06T00:00:00Z")])) == []


def test_push_after_da_review_makes_it_wait_again():
    result = waiting(pr(commits=[commit("2026-12-07T00:00:00Z")], reviews=[review("2026-12-06T00:00:00Z")]))
    assert [w["since"] for w in result] == ["2026-12-07T00:00:00+00:00"]


def test_da_comment_counts_as_da_activity():
    assert waiting(pr(comments=[comment("2026-12-05T00:00:00Z", author="boss")])) == []


def test_closed_and_da_authored_prs_never_wait():
    assert waiting(pr(1, state="closed", merged=True, closed_at="2026-12-02T00:00:00Z"), pr(2, author="Boss")) == []


def test_bot_comment_does_not_count_as_team_activity():
    result = waiting(pr(reviews=[review("2026-12-04T00:00:00Z")],
                        comments=[comment("2026-12-06T00:00:00Z", author="app", is_bot=True)]))
    assert result == []


def test_login_case_is_ignored():
    assert waiting(pr(reviews=[review("2026-12-06T00:00:00Z", author="BOSS")])) == []


def test_oldest_waiting_first():
    result = waiting(pr(1, created_at="2026-12-08T00:00:00Z"), pr(2, created_at="2026-12-03T00:00:00Z"))
    assert [w["pr"] for w in result] == [2, 1]
