import json
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
import yaml

from tests.gitutil import git

import tools.erd_scope as erd_scope
import tools.erd_session as erd_session
from tools.erd_edit import EditError
from tools.erd_scope import ScopeNeedsConfirmation
from tools.erd_session import Session

MODEL = "models/sqlserver/AdventureWorks2019"
BUILD = f"{MODEL}/dbo.AWBuildVersion.yaml"
BUILD_ID = "sqlserver.aw2019.dbo.aw_build_version"
SHIFT = f"{MODEL}/HumanResources.Shift.yaml"
SHIFT_ID = "sqlserver.aw2019.human_resources.shift"
WHOLE = {"model": MODEL, "whole_model": True, "depth": 1}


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


def test_layout_ignores_infinite_and_huge_points_and_stays_valid_json(repo):
    s = Session(repo)
    s.layout_put(MODEL, {BUILD_ID: [float("inf"), 0], SHIFT_ID: [float("nan"), 1], "x": [10 ** 400, 2]})
    json.loads(layout_path(repo).read_text(encoding="utf-8"), parse_constant=lambda c: 1 / 0)
    layout_path(repo).write_text(json.dumps({MODEL: {BUILD_ID: [float("inf"), 0], SHIFT_ID: [1, 2]}}),
                                 encoding="utf-8")
    assert s.layout_get() == {MODEL: {SHIFT_ID: [1, 2]}}


def test_a_deeply_nested_layout_file_is_unreadable_not_an_error(repo):
    s = Session(repo)
    layout_path(repo).write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
    assert s.layout_get() == {}
    s.set_scope(WHOLE)
    assert any("positions could not be read" in n for n in s.diagram()["notes"])
    s.layout_put(MODEL, {BUILD_ID: [1, 2]})
    assert s.layout_get() == {MODEL: {BUILD_ID: [1, 2]}}


def test_layout_put_for_an_unknown_model_is_refused(repo):
    with pytest.raises(ValueError):
        Session(repo).layout_put("models/nope/nope", {})
    assert not layout_path(repo).exists()


def test_layout_outside_a_git_clone_stays_in_memory_and_creates_no_git_folder(tmp_path):
    root = tmp_path / "plain"
    root.mkdir()
    shutil.copytree("tests/fixtures/models", root / "models")
    s = Session(root)
    s.layout_put(MODEL, {BUILD_ID: [10, 20]})
    assert s.layout_get() == {MODEL: {BUILD_ID: [10, 20]}}
    assert not (root / ".git").exists()
    assert Session(root).layout_get() == {}
    s.set_scope(WHOLE)
    assert any("kept only while the editor is open" in n for n in s.diagram()["notes"])


def test_layout_file_is_inside_git_dir(repo):
    s = Session(repo)
    s.layout_put(MODEL, {BUILD_ID: [10, 20]})
    assert git(repo, "status", "--porcelain") == ""
    assert json.loads(layout_path(repo).read_text(encoding="utf-8"))


def test_poll_is_false_when_an_edit_lands_while_it_reads(repo, monkeypatch):
    import tools.erd_session as module
    s = Session(repo)
    real = module._read_files
    started = []

    def reading(root):
        files = real(root)
        if not started:
            started.append(threading.Thread(target=s.edit, args=(add(BUILD_ID, "Racy Note"),)))
            started[0].start()
            started[0].join(timeout=3)  # blocks on the session lock when poll() holds it
        return files

    monkeypatch.setattr(module, "_read_files", reading)
    assert s.poll() is False
    started[0].join()
    assert s.poll() is False


def test_non_utf8_file_is_a_problem_not_a_crash(repo):
    path = repo / SHIFT
    path.write_bytes(path.read_bytes() + b"# \xe9\n")
    s = Session(repo)  # a tree that already has such a file
    s.set_scope(WHOLE)
    assert "not valid UTF-8" in s.diagram()["problem"]
    path.write_bytes(path.read_bytes().replace(b"# \xe9\n", b""))
    s = Session(repo)
    s.set_scope(WHOLE)
    good = s.diagram()
    other = repo / BUILD
    other.write_bytes(other.read_bytes() + b"\xff\xfe")
    assert s.poll() is True
    bad = s.diagram()
    assert "not valid UTF-8" in bad["problem"] and bad["models"] == good["models"]
    assert s.models() and s.changed_files() == [BUILD] and s.layout_get() is not None
    with pytest.raises(EditError):
        s.edit(add(SHIFT_ID, "Release Notes"))


def test_models_keeps_a_model_with_an_unreadable_file_and_marks_it(repo):
    s = Session(repo)
    known = next(m for m in s.models() if m["key"] == MODEL)
    assert "problem" not in known
    other = next(m for m in s.models() if m["key"] != MODEL)
    for victim, reason in ((SHIFT, "not valid UTF-8"), (f"{MODEL}/model.yaml", "not valid UTF-8")):
        path = repo / victim
        original = path.read_bytes()
        path.write_bytes(original + b"\xff\xfe")
        found = {m["key"]: m for m in s.models()}
        assert reason in found[MODEL]["problem"] and victim in found[MODEL]["problem"]
        assert {k: v for k, v in found[MODEL].items() if k != "problem"} == known
        assert found[other["key"]] == other and "problem" not in other
        path.write_bytes(original)
        assert "problem" not in next(m for m in s.models() if m["key"] == MODEL)


def test_read_failure_is_a_problem_not_a_crash(repo, monkeypatch):
    import tools.erd_session as module
    s = Session(repo)
    s.set_scope(WHOLE)
    good = s.diagram()
    s.models()

    def broken(root):
        raise PermissionError("no")

    monkeypatch.setattr(module, "_read_files", broken)
    bad = s.diagram()
    assert "could not be read" in bad["problem"] and bad["models"] == good["models"]
    assert all("problem" in m for m in s.models())
    assert s.changed_files() == [] and s.layout_get() == {}
    assert s.poll() is False
    with pytest.raises(EditError):
        s.edit(add(BUILD_ID, "X"))


def test_line_ending_change_then_edit_leaves_poll_quiet(repo):
    s = Session(repo)
    path = repo / SHIFT
    path.write_bytes(path.read_bytes() + b"# a\r# b\n")
    assert s.poll() is True
    s.edit(add(SHIFT_ID, "Cr Note"))
    assert s.poll() is False


def test_deleting_a_scoped_table_returns_last_good_diagram_with_problem(repo):
    s = Session(repo)
    s.set_scope({"model": MODEL, "tables": ["*AWBuildVersion*"], "depth": 0})
    good = s.diagram()
    assert good["models"]
    (repo / BUILD).unlink()
    bad = s.diagram()
    assert "problem" in bad and bad["models"] == good["models"]


def test_diagram_past_the_warn_limit_after_outside_change_reports_problem(repo, monkeypatch):
    s = Session(repo)
    s.set_scope({"model": MODEL, "areas": ["dbo"], "depth": 0})
    good = s.diagram()
    monkeypatch.setattr(erd_scope, "WARN_AT", 1)
    path = repo / SHIFT
    path.write_bytes(path.read_bytes() + b"# touched\n")
    bad = s.diagram()
    assert "tables would load" in bad["problem"] and "ScopeNeedsConfirmation" not in bad["problem"] and bad["models"] == good["models"]


def test_failure_in_os_replace_leaves_no_temp_file(repo, monkeypatch):
    import os
    before = snapshot(repo)

    def broken(*args):
        raise OSError("disk says no")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError):
        Session(repo).edit(add(BUILD_ID, "Release Notes"))
    monkeypatch.undo()
    assert snapshot(repo) == before


def test_rename_and_delete_edits_through_the_session(repo):
    s = Session(repo)
    result = s.edit({"op": "set_table", "id": BUILD_ID, "fields": {"name": "AWBuildVersion2"}})
    new = f"{MODEL}/dbo.AWBuildVersion2.yaml"
    assert sorted(result["changed"]) == sorted([BUILD, new])
    assert not (repo / BUILD).exists() and (repo / new).exists()
    assert s.poll() is False
    s.edit({"op": "delete_table", "id": BUILD_ID})
    assert not (repo / new).exists() and s.poll() is False
    assert new not in s.changed_files() and BUILD in s.changed_files()


def test_clone_with_only_origin_main_uses_it_as_base(repo, tmp_path):
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(repo), str(clone))
    git(clone, "checkout", "-q", "-b", "work")
    git(clone, "branch", "-q", "-D", "main")
    path = clone / SHIFT
    path.write_bytes(path.read_bytes() + b"# on work\n")
    git(clone, "commit", "-qam", "work")
    s = Session(clone)
    assert s.changed_files() == [SHIFT] and s.notes == []


def test_repo_without_commits_falls_back_to_working_files(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    shutil.copytree("tests/fixtures/models", root / "models")
    git(root, "init", "-q", "-b", "main")
    s = Session(root)
    assert s.changed_files() == [] and s.notes


def test_layout_put_refuses_a_non_mapping(repo):
    with pytest.raises(ValueError):
        Session(repo).layout_put(MODEL, [1, 2])


def test_git_files_matches_model_files_on_awkward_paths(repo):
    from tools.check_parse import model_files
    from tools.erd_session import _git_files
    folder = repo / MODEL
    (folder / "with space.yaml").write_bytes(b"a: 1\n")
    (folder / "café 日本.yaml").write_bytes("name: zë\n".encode("utf-8"))
    (folder / "empty.yaml").write_bytes(b"")
    (folder / "lookalike.yaml").write_bytes(
        b"a: 1\n0123456789012345678901234567890123456789 blob 5\nxx\n0123456789012345678901234567890123456789 missing\n")
    (folder / "binary.yaml").write_bytes(b"\xff\xfe\x00bad\r\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "awkward")
    assert _git_files(repo, "HEAD") == model_files("HEAD", repo)


def test_git_files_returns_none_when_git_fails(repo):
    from tools.erd_session import _git_files
    assert _git_files(repo, "no-such-ref") is None


def test_git_files_returns_none_on_a_missing_object(repo, monkeypatch):
    import tools.erd_session as module
    real = module.subprocess.run

    def fake(args, **kwargs):
        if args[:3] == ["git", "cat-file", "--batch"]:
            return subprocess.CompletedProcess(args, 0, stdout=b"0" * 40 + b" missing\n", stderr=b"")
        return real(args, **kwargs)

    monkeypatch.setattr(module.subprocess, "run", fake)
    assert module._git_files(repo, "HEAD") is None


def test_session_falls_back_when_the_base_read_fails(repo, monkeypatch):
    import tools.erd_session as module
    monkeypatch.setattr(module, "_git_files", lambda root, rev: None)
    s = Session(repo)
    assert s.changed_files() == [] and any("working" in n for n in s.notes)


def test_table_returns_parsed_data_text_and_repo_relative_path(repo):
    got = Session(repo).table(BUILD_ID)
    assert got["id"] == BUILD_ID and got["kind"] == "table"
    assert got["path"].endswith("dbo.AWBuildVersion.yaml") and "\\" not in got["path"]
    assert got["data"]["attributes"][0]["physical"]["name"] == "SystemInformationID"
    on_disk = (repo / got["path"]).read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert got["text"] == on_disk


def test_table_of_a_column_or_relationship_id_is_not_found(repo):
    s = Session(repo)
    data = yaml.safe_load((repo / BUILD).read_text(encoding="utf-8"))
    with pytest.raises(LookupError):
        s.table(data["attributes"][0]["id"])
    for path in (repo / MODEL).glob("*.yaml"):
        for rel in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("relationships") or []:
            with pytest.raises(LookupError):
                s.table(rel["id"])
            return


def test_table_unknown_id_and_non_text_id_raise_lookup_error(repo):
    s = Session(repo)
    for bad in ("no.such.table", "", None, 5, ["x"]):
        with pytest.raises(LookupError, match="no table"):
            s.table(bad)


def test_table_survives_other_broken_files(repo):
    # both sort before the real file (dbo.AWBuildVersion.yaml) and mention the id
    (repo / f"{MODEL}/dbo.AA1.yaml").write_bytes(f"id: {BUILD_ID}\n".encode() + b"\xff\xfe\x00bad")
    (repo / f"{MODEL}/dbo.AA2.yaml").write_text(f"{BUILD_ID}: [", encoding="utf-8")
    got = Session(repo).table(BUILD_ID)
    assert got["id"] == BUILD_ID and got["path"] == BUILD


def test_table_with_nonconforming_yaml_values_is_json_safe(repo):
    (repo / f"{MODEL}/dbo.Odd.yaml").write_text(
        "id: odd.table\nd: 2020-01-01\nt: 2020-01-01 10:00:00\nb: !!binary aGk=\nn: .nan\ni: .inf\n"
        "2021-02-03: x\n5: y\nl: [2020-01-01]\n", encoding="utf-8")
    got = Session(repo).table("odd.table")
    json.dumps(got, allow_nan=False)
    data = got["data"]
    assert data["d"] == "2020-01-01" and data["b"] == "hi" and data["n"] is None and data["i"] is None
    assert data["2021-02-03"] == "x" and data["5"] == "y" and data["l"] == ["2020-01-01"]


def test_table_file_that_is_not_a_mapping_is_not_found(repo):
    (repo / f"{MODEL}/dbo.List.yaml").write_text("- id: list.table\n", encoding="utf-8")
    with pytest.raises(LookupError):
        Session(repo).table("list.table")


def test_table_in_a_broken_file_raises_lookup_error_without_a_path(repo):
    s = Session(repo)
    for blob in (b"id: " + SHIFT_ID.encode() + b"\n\xff\xfe", (SHIFT_ID + ": [").encode()):
        (repo / SHIFT).write_bytes(blob)
        with pytest.raises(LookupError) as caught:
            s.table(SHIFT_ID)
        assert str(caught.value) == f"no table {SHIFT_ID}" and str(repo) not in str(caught.value)


def test_table_sees_an_outside_edit(repo):
    s = Session(repo)
    path = repo / BUILD
    text = path.read_bytes().decode("utf-8")
    old = s.table(BUILD_ID)["data"]["description"]
    path.write_bytes(text.replace(old, "Changed outside.", 1).encode("utf-8"))
    assert s.table(BUILD_ID)["data"]["description"] == "Changed outside."


def test_table_with_self_referencing_or_very_deep_yaml_is_json_safe(repo):
    deep = "[" * 150 + "]" * 150
    (repo / f"{MODEL}/dbo.Cyc.yaml").write_text(
        f"id: cyc.table\na: &a {{b: *a, c: 1}}\nl: &l [*l, 2]\ndeep: {deep}\n", encoding="utf-8")
    got = Session(repo).table("cyc.table")
    json.dumps(got, allow_nan=False)
    assert got["data"]["a"] == {"b": None, "c": 1} and got["data"]["l"] == [None, 2]
    too_deep = "[" * 300 + "]" * 300
    (repo / f"{MODEL}/dbo.Cyc.yaml").write_text(f"id: cyc.table\ndeep: {too_deep}\n", encoding="utf-8")
    json.dumps(Session(repo).table("cyc.table"), allow_nan=False)


WIDGET_ADD = {"op": "add_table", "model": MODEL, "schema": "HumanResources", "name": "Widget", "kind": "table",
              "description": "A widget.", "owner": "hr", "columns": [column("WidgetID")], "primary": []}


def test_deleting_a_table_that_exists_only_in_the_working_tree_empties_the_diagram_plainly(repo):
    s = Session(repo)
    s.edit(WIDGET_ADD)
    s.set_scope({"model": MODEL, "tables": ["HumanResources.Widget"], "depth": 0})
    ident = next(n["id"] for m in s.diagram()["models"] for n in m["nodes"] if n["name"] == "HumanResources.Widget")
    s.edit({"op": "delete_table", "id": ident})
    gone = s.diagram()
    assert gone["models"] == []
    assert gone["problem"] == ("No tables match the chosen scope any more (the table you deleted was the "
                               "only one). Change the scope to see other tables.")


def test_a_scope_emptied_by_an_outside_change_keeps_the_last_diagram_in_plain_words(repo):
    s = Session(repo)
    s.edit(WIDGET_ADD)
    s.set_scope({"model": MODEL, "tables": ["HumanResources.Widget"], "depth": 0})
    good = s.diagram()
    (repo / MODEL / "HumanResources.Widget.yaml").unlink()  # not this editor's deletion
    bad = s.diagram()
    assert bad["models"] == good["models"] and "problem" in bad
    assert "ScopeEmpty" not in bad["problem"] and "nothing matches" in bad["problem"]


def test_deleting_one_of_several_scoped_tables_keeps_the_others(repo):
    s = Session(repo)
    s.edit(WIDGET_ADD)
    s.set_scope({"model": MODEL, "tables": ["HumanResources.Widget", "HumanResources.Shift",
                                            "HumanResources.Department"], "depth": 0})
    ident = next(n["id"] for m in s.diagram()["models"] for n in m["nodes"] if n["name"] == "HumanResources.Widget")
    s.edit({"op": "delete_table", "id": ident})
    after = s.diagram()
    assert "problem" not in after
    assert sorted(n["name"] for m in after["models"] for n in m["nodes"] if n["kind"] != "stub") == [
        "HumanResources.Department", "HumanResources.Shift"]


def test_add_with_a_name_that_cannot_be_a_file_name_leaves_the_tree_untouched(repo):
    before = snapshot(repo)
    for name in ("a:b", "a*b", "a|b", "a\x00b"):
        with pytest.raises(EditError):
            Session(repo).edit({**WIDGET_ADD, "name": name, "area": "HumanResources"})
    assert snapshot(repo) == before and git(repo, "status", "--porcelain") == ""


def test_a_failed_delete_during_a_rename_restores_every_file(repo, monkeypatch):
    before = snapshot(repo)
    real = Path.unlink

    def broken(self, *args, **kwargs):
        if self == repo / SHIFT:
            raise PermissionError("file is open in another program")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", broken)
    with pytest.raises(OSError):
        Session(repo).edit({"op": "set_table", "id": SHIFT_ID, "fields": {"name": "ShiftX"}})
    monkeypatch.undo()
    assert snapshot(repo) == before and git(repo, "status", "--porcelain") == ""


def test_a_failed_second_write_restores_the_first(repo, monkeypatch):
    import os
    before = snapshot(repo)
    real, calls = os.replace, []

    def second_fails(*args):
        calls.append(args)
        if len(calls) == 2:
            raise ValueError("embedded null byte")
        return real(*args)

    monkeypatch.setattr(os, "replace", second_fails)
    with pytest.raises(ValueError):
        Session(repo).edit({**WIDGET_ADD, "area": "HumanResources"})
    monkeypatch.undo()
    assert snapshot(repo) == before and git(repo, "status", "--porcelain") == ""


def test_session_never_deletes_the_file_it_just_wrote_under_another_letter_case(repo, monkeypatch):
    import tools.erd_session as module
    old = repo / SHIFT
    lower = f"{MODEL}/HumanResources.shift.yaml"
    text = old.read_text(encoding="utf-8")
    monkeypatch.setattr(module, "apply_edit", lambda files, edit: {lower: text, SHIFT: None})
    Session(repo).edit({"op": "set_table", "id": SHIFT_ID, "fields": {}})
    assert (repo / lower).exists()


def test_a_deleted_table_restored_outside_is_no_longer_this_editors_deletion(repo):
    s = Session(repo)
    s.edit(WIDGET_ADD)
    s.set_scope({"model": MODEL, "tables": ["HumanResources.Widget"], "depth": 0})
    good = s.diagram()
    path = repo / MODEL / "HumanResources.Widget.yaml"
    saved = path.read_bytes()
    ident = next(n["id"] for m in good["models"] for n in m["nodes"] if n["name"] == "HumanResources.Widget")
    s.edit({"op": "delete_table", "id": ident})
    assert s.diagram()["models"] == []
    path.write_bytes(saved)  # put back byte for byte outside the editor: the cached diagram is served
    assert s.diagram()["models"] == good["models"]
    path.unlink()  # deleted outside the editor this time
    bad = s.diagram()
    assert "the table you deleted" not in bad["problem"] and "nothing matches" in bad["problem"]
    assert bad["models"] == good["models"]


def test_renaming_a_scoped_table_is_not_a_deletion(repo):
    s = Session(repo)
    s.set_scope({"model": MODEL, "tables": ["HumanResources.Shift", "HumanResources.Department"], "depth": 0})
    s.diagram()
    s.edit({"op": "set_table", "id": SHIFT_ID, "fields": {"name": "ShiftX"}})
    after = s.diagram()
    assert "the table you deleted" not in after.get("problem", "")
    assert any(n["name"] == "HumanResources.Department" for m in after["models"] for n in m["nodes"])


# --- since: what others changed after my last commit ---

ME = "me@example.com"
OTHER = "other@example.com"


def _commit_as(root, email, message):
    git(root, "add", "-A")
    git(root, "-c", f"user.email={email}", "commit", "-q", "--allow-empty", "-m", message)


def since_repo(repo, monkeypatch, tmp_path, other_edit=None):
    """Branch model/x: my commit, then another author's commit that runs other_edit (default: a new column)."""
    empty = tmp_path / "empty.gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    git(repo, "config", "user.email", ME)
    git(repo, "checkout", "-q", "-b", "model/x")
    _commit_as(repo, ME, "mine")
    Session(repo).edit(other_edit or add(BUILD_ID, "Their Column"))
    _commit_as(repo, OTHER, "theirs")
    return repo


def test_diagram_marks_what_others_changed_since_my_last_commit(repo, monkeypatch, tmp_path):
    since_repo(repo, monkeypatch, tmp_path)
    s = Session(repo)
    s.set_scope(WHOLE)
    d = s.diagram()
    node = table(d, BUILD_ID)
    assert node["since"] == "changed"
    assert [c["since"] for c in node["columns"] if c["name"] == "Their Column"] == ["added"]
    assert d["models"][0]["since"]["count"] >= 2


def test_diagram_without_a_since_side_has_no_since_keys(repo):
    s = Session(repo)
    s.set_scope(WHOLE)
    d = s.diagram()
    assert "since" not in json.dumps(d) and d["notes"] == [] and s.since_files() == []


def test_the_diagram_shows_why_there_is_no_since_side_without_touching_session_notes(repo, monkeypatch, tmp_path):
    empty = tmp_path / "empty.gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    git(repo, "config", "user.email", ME)
    git(repo, "checkout", "-q", "-b", "model/y")
    Session(repo).edit(add(BUILD_ID, "Their Column"))
    _commit_as(repo, OTHER, "theirs")
    s = Session(repo)
    s.set_scope(WHOLE)
    assert "no commit of yours on this branch yet." in s.diagram()["notes"]
    assert s.diagram()["notes"].count("no commit of yours on this branch yet.") == 1
    assert s.notes == []


def test_since_files_lists_the_paths_changed_since(repo, monkeypatch, tmp_path):
    since_repo(repo, monkeypatch, tmp_path)
    s = Session(repo)
    assert s.since_files() == [BUILD]
    s.edit(add(SHIFT_ID, "Mine Too"))
    assert s.since_files() == [SHIFT, BUILD]


def test_a_scope_that_matches_nothing_at_the_since_commit_still_loads(repo, monkeypatch, tmp_path):
    since_repo(repo, monkeypatch, tmp_path, other_edit=WIDGET_ADD)
    s = Session(repo)
    real = erd_session.build_diagram

    def build(base, files, **kw):  # the since side raises what a scope with no match at that commit raises
        if base is s._since:
            raise erd_scope.ScopeEmpty("nothing matches HumanResources.Widget*")
        return real(base, files, **kw)

    monkeypatch.setattr(erd_session, "build_diagram", build)
    s.set_scope({"model": MODEL, "tables": ["HumanResources.Widget*"], "depth": 0})
    d = s.diagram()
    assert "problem" not in d and any(n["name"].endswith("Widget") for m in d["models"] for n in m["nodes"])
    assert '"since"' not in json.dumps(d)
    assert any(n.startswith("Changes since your last save could not be marked: ") and n.endswith(".")
               for n in d["notes"])
    assert len([n for n in s.diagram()["notes"] if n.startswith("Changes since")]) == 1
    monkeypatch.setattr(erd_session, "build_diagram", real)
    s.set_scope({"model": MODEL, "tables": ["HumanResources.Widget*"], "depth": 0})
    assert not [n for n in s.diagram()["notes"] if n.startswith("Changes since")]


def test_invalid_yaml_at_the_since_commit_is_a_note_not_an_error(repo, monkeypatch, tmp_path):
    empty = tmp_path / "empty.gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    git(repo, "config", "user.email", ME)
    git(repo, "checkout", "-q", "-b", "model/x")
    (repo / SHIFT).write_text("a: [\n", encoding="utf-8")
    _commit_as(repo, ME, "mine, broken")
    (repo / SHIFT).write_bytes((repo / SHIFT).read_bytes().replace(b"a: [", b"a: []"))
    git(repo, "checkout", "-q", "main", "--", SHIFT)
    _commit_as(repo, OTHER, "theirs, fixed")
    s = Session(repo)
    s.set_scope(WHOLE)
    d = s.diagram()
    assert "problem" not in d and '"since"' not in json.dumps(d)
    assert any(n.startswith("Changes since your last save could not be marked") for n in d["notes"])


def test_unknown_since_ref_raises_value_error(repo):
    with pytest.raises(ValueError):
        Session(repo, since_ref="no-such-ref")


def test_session_does_not_run_git_write_commands(repo, monkeypatch, tmp_path):
    since_repo(repo, monkeypatch, tmp_path)
    calls = []
    real = subprocess.run

    def recording(argv, *a, **kw):
        calls.append(list(argv))
        return real(argv, *a, **kw)

    monkeypatch.setattr(subprocess, "run", recording)
    s = Session(repo)
    s.set_scope(WHOLE)
    s.diagram()
    s.since_files()
    assert calls
    banned = {"add", "commit", "push", "switch", "checkout", "branch", "pull", "merge", "rebase", "reset",
              "tag", "stash"}
    for argv in calls:
        assert argv[0] == "git"
        rest, subs = argv[1:], []
        while rest:
            if rest[0] == "-c":
                rest = rest[2:]
            elif rest[0].startswith("-"):
                rest = rest[1:]
            else:
                subs.append(rest[0])
                break
        assert subs and not set(subs) & banned, argv
