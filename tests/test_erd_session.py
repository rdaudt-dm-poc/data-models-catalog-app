import json
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
import yaml

import tools.erd_scope as erd_scope
from tools.erd_edit import EditError
from tools.erd_scope import ScopeNeedsConfirmation
from tools.erd_session import Session

MODEL = "models/sqlserver/AdventureWorks2019"
BUILD = f"{MODEL}/dbo.AWBuildVersion.yaml"
BUILD_ID = "sqlserver.aw2019.dbo.aw_build_version"
SHIFT = f"{MODEL}/HumanResources.Shift.yaml"
SHIFT_ID = "sqlserver.aw2019.human_resources.shift"
WHOLE = {"model": MODEL, "whole_model": True, "depth": 1}


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "core.autocrlf=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    shutil.copytree("tests/fixtures/models", root / "models")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "models")
    return root


def column(name):
    return {"name": name, "type": "nvarchar(50)", "nullable": True, "description": "Free text.",
            "logical_name": "", "classification": "internal", "pk": False}


def add(table, name):
    return {"op": "add_column", "table": table, "column": column(name)}


def table(diagram, ident):
    return next(t for m in diagram["models"] for t in m["nodes"] if t["id"] == ident)


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "models").rglob("*") if p.is_file()}


def layout_path(repo):
    path = Path(git(repo, "rev-parse", "--git-path", "erd-layout.json"))
    return path if path.is_absolute() else repo / path


def test_models_lists_the_fixture_model_with_areas_and_count(repo):
    found = next(m for m in Session(repo).models() if m["key"] == MODEL)
    assert found["key"] == MODEL and found["platform"] == "sqlserver"
    assert BUILD_ID in found["areas"]["dbo"]
    assert found["tables"] == sum(len(ids) for ids in found["areas"].values())
    assert found["tables"] == 91


def test_diagram_marks_nothing_when_unchanged_and_marks_an_added_column_after_edit(repo):
    s = Session(repo)
    s.set_scope(WHOLE)
    d = s.diagram()
    assert "problem" not in d
    assert {c["status"] for m in d["models"] for t in m["nodes"] for c in t["columns"]} == {"unchanged"}
    s.edit(add(BUILD_ID, "Release Notes"))
    added = [c for c in table(s.diagram(), BUILD_ID)["columns"] if c["status"] == "added"]
    assert [c["name"] for c in added] == ["Release Notes"]


def test_edit_writes_file_and_keeps_crlf_of_untouched_files(repo):
    before = snapshot(repo)
    s = Session(repo)
    assert s.edit(add(BUILD_ID, "Release Notes")) == {"changed": [BUILD]}
    after = snapshot(repo)
    assert after[BUILD] != before[BUILD] and b"Release Notes" in after[BUILD]
    assert {p: b for p, b in after.items() if p != BUILD} == {p: b for p, b in before.items() if p != BUILD}
    assert not [p for p in (repo / MODEL).iterdir() if p.suffix == ".tmp"]


def test_edit_keeps_the_line_ending_of_the_file_it_changes(repo):
    path = repo / BUILD
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    Session(repo).edit(add(BUILD_ID, "Release Notes"))
    data = path.read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") > 0
    other = repo / SHIFT
    other.write_bytes(other.read_bytes().replace(b"\r\n", b"\n"))
    Session(repo).edit(add(SHIFT_ID, "Release Notes"))
    assert b"\r" not in other.read_bytes()


def test_poll_ignores_own_writes_but_sees_outside_changes(repo):
    s = Session(repo)
    assert s.poll() is False
    s.edit(add(BUILD_ID, "Release Notes"))
    assert s.poll() is False
    path = repo / SHIFT
    path.write_bytes(path.read_bytes() + b"# touched\n")
    assert s.poll() is True
    assert s.poll() is False


def test_unparsable_outside_change_keeps_last_good_diagram_and_reports_problem(repo):
    s = Session(repo)
    s.set_scope(WHOLE)
    good = s.diagram()
    (repo / SHIFT).write_text("a: [\n", encoding="utf-8")
    bad = s.diagram()
    assert "HumanResources.Shift.yaml" in bad["problem"]
    assert bad["models"] == good["models"]


def test_concurrent_edits_both_land(repo):
    s = Session(repo)
    errors = []

    def run(name):
        try:
            s.edit(add(BUILD_ID, name))
        except Exception as error:  # pragma: no cover
            errors.append(error)

    threads = [threading.Thread(target=run, args=(n,)) for n in ("Alpha Note", "Beta Note")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    names = [a["physical"]["name"] for a in yaml.safe_load((repo / BUILD).read_text(encoding="utf-8"))["attributes"]]
    assert "Alpha Note" in names and "Beta Note" in names


def test_base_falls_back_to_main_then_to_working_files(repo):
    git(repo, "checkout", "-q", "-b", "work")
    path = repo / SHIFT
    path.write_bytes(path.read_bytes() + b"# on work\n")
    git(repo, "commit", "-qam", "work")
    s = Session(repo)
    assert s.changed_files() == [SHIFT] and s.notes == []
    git(repo, "branch", "-q", "-m", "main", "trunk")
    s = Session(repo)
    assert s.changed_files() == [] and any("working" in n for n in s.notes)
    path.write_bytes(path.read_bytes() + b"# later\n")
    assert s.changed_files() == [SHIFT]
    assert Session(repo, base_ref="trunk").changed_files() == [SHIFT]


def test_scope_over_warn_limit_raises_needs_confirmation(repo, monkeypatch):
    monkeypatch.setattr(erd_scope, "WARN_AT", 10)
    with pytest.raises(ScopeNeedsConfirmation):
        Session(repo).set_scope(WHOLE)


def test_allow_large_loads_it(repo, monkeypatch):
    monkeypatch.setattr(erd_scope, "WARN_AT", 10)
    s = Session(repo)
    s.set_scope({**WHOLE, "allow_large": True})
    assert len(s.diagram()["models"][0]["nodes"]) > 10


def test_changed_files_lists_edited_paths_only(repo):
    s = Session(repo)
    assert s.changed_files() == []
    s.edit(add(BUILD_ID, "Release Notes"))
    assert s.changed_files() == [BUILD]


def test_failed_edit_raises_and_writes_nothing(repo):
    before = snapshot(repo)
    with pytest.raises(EditError):
        Session(repo).edit({"op": "add_column", "table": "no.such.table", "column": column("X")})
    assert snapshot(repo) == before


def test_layout_round_trip_drops_unknown_ids_and_survives_corrupt_file(repo):
    s = Session(repo)
    assert s.layout_get() == {}
    s.layout_put(MODEL, {BUILD_ID: [10, 20], "no.such.table": [1, 2]})
    assert s.layout_get() == {MODEL: {BUILD_ID: [10, 20]}}
    assert Session(repo).layout_get() == {MODEL: {BUILD_ID: [10, 20]}}
    layout_path(repo).write_text("{not json", encoding="utf-8")
    assert s.layout_get() == {}
    s.layout_put(MODEL, {BUILD_ID: [3, 4]})
    assert s.layout_get() == {MODEL: {BUILD_ID: [3, 4]}}


def test_layout_file_is_inside_git_dir(repo):
    s = Session(repo)
    s.layout_put(MODEL, {BUILD_ID: [10, 20]})
    assert git(repo, "status", "--porcelain") == ""
    assert json.loads(layout_path(repo).read_text(encoding="utf-8"))
