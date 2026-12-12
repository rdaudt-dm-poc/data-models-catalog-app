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
