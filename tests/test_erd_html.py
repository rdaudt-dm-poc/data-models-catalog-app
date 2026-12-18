import json
import re

from tools import erd_html, erd_scope
from tools.erd_html import render_page

SCRIPT = "</script><script>alert(1)</script>"
IMG = '"><img src=x onerror=alert(1)>'
HOSTILE = [SCRIPT, IMG, "line\u2028sep\u2029para", 'quo"te\'s & <b>']


def node(ident, name):
    return {"id": ident, "name": name, "schema": "S", "kind": "table", "status": "unchanged",
            "columns": [{"id": ident + ".c", "name": name + IMG, "type": "int", "nullable": False,
                         "pk": True, "status": "unchanged", "detail": SCRIPT, "marks": []}],
            "marks": [], "impact": []}


def diagram(title="T"):
    nodes = [node(f"n{i}", h) for i, h in enumerate(HOSTILE)]
    edge = {"id": HOSTILE[0], "from": "n0", "to": "n1", "columns": [[HOSTILE[1], HOSTILE[2]]],
            "cardinality": HOSTILE[3], "kind": "relationship", "status": "unchanged"}
    model = {"key": "models/x/" + SCRIPT, "areas": {IMG: ["n0"]}, "nodes": nodes, "edges": [edge],
             "changed": [], "default": ["n0"], "index": [{"id": "n0", "name": SCRIPT, "area": IMG}],
             "scope": {"description": HOSTILE[3], "loaded": 4, "total": 4}}
    return {"version": 1, "title": title, "notes": [SCRIPT], "models": [model]}


SVG_NS = "http://www.w3.org/2000/svg"  # the one allow-listed URL: a namespace name, never fetched


def data_block(page):
    m = re.search(r'<script type="application/json" id="erd-data">(.*?)</script>', page, re.S)
    return m.group(1)


def test_page_has_no_remote_references():
    page = render_page(diagram())
    outside = page.replace(data_block(page), "")

    assert not re.search(r"https?://|//cdn", page.replace(SVG_NS, ""))
    assert not re.search(r"\b(src|href)\s*=", outside)
    assert "@import" not in outside and "url(" not in outside


def test_hostile_names_cannot_close_the_data_script():
    d = diagram()
    page = render_page(d)

    raw = data_block(page)
    assert json.loads(raw) == {**d, "limits": {"detail_below": erd_scope.DETAIL_BELOW}}
    outside = page.replace(raw, "")
    for payload in (SCRIPT, IMG, "\u2028", "\u2029", "<img"):
        assert payload not in page, payload
    assert page.count("</script>") == page.count("<script")
    assert page.count("<script") == 2
    assert "alert" not in outside


def test_title_is_escaped():
    page = render_page(diagram(title=SCRIPT + IMG))

    head = page.split("</title>")[0]
    assert "<title>&lt;/script&gt;" in head
    assert head.count("<title>") == 1
    assert "<img" not in page


def asset(name):
    return (erd_html.ASSETS / name).read_text(encoding="utf-8")


def test_data_block_contains_no_markup_or_line_separators():
    raw = data_block(render_page(diagram()))

    for ch in ("<", ">", "&", "\u2028", "\u2029"):
        assert ch not in raw, repr(ch)


def test_inlined_assets_cannot_close_or_open_elements():
    for name in ("erd.js", "layout.js", "erd.css"):
        text = asset(name).lower()
        for needle in ("<script", "</script", "<!--", "</style"):
            assert needle not in text, (name, needle)


def test_canvas_text_cannot_be_selected():
    # Clicking or dragging on the canvas must not paint the browser's blue text selection on tables.
    rule = re.search(r"\.canvas\s*\{([^}]*)\}", asset("erd.css")).group(1)
    assert re.search(r"(?<!-)user-select\s*:\s*none", rule)
    assert re.search(r"-webkit-user-select\s*:\s*none", rule)


SINKS = [r"innerHTML", r"outerHTML", r"insertAdjacentHTML", r"document\s*\.\s*write", r"\beval\s*\(",
         r"new\s+Function", r"\bFunction\s*\(", r"set(Timeout|Interval)\s*\(\s*[\"'`]",
         r"setAttribute(NS)?\s*\(\s*[\"']\s*(href|src|style|on\w*)\s*[\"']",
         r"\.(href|src|srcdoc|onclick|onerror|onload)\s*="]


def test_renderer_uses_no_dangerous_sinks():
    for name in ("erd.js", "layout.js", "page.html", "erd.css"):
        text = asset(name)
        for sink in SINKS:
            assert not re.search(sink, text), (name, sink)
    assert "JSON.parse" in asset("erd.js")


def test_page_inlines_layout_and_renderer_in_one_script():
    page = render_page(diagram())

    assert page.index("root.ErdLayout") < page.index('JSON.parse(document.getElementById')
    assert page.count("<script") == 2


def test_csp_meta_restricts_everything_but_inline_script_and_style():
    page = render_page(diagram())

    meta = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', page).group(1)
    directives = {d.split()[0]: d.split()[1:] for d in meta.split(";") if d.strip()}
    assert directives == {"default-src": ["'none'"], "script-src": ["'unsafe-inline'"],
                          "style-src": ["'unsafe-inline'"], "form-action": ["'none'"], "base-uri": ["'none'"]}


def test_other_urls_still_fail_the_remote_check():
    assert re.search(r"https?://|//cdn", "x http://evil.example/a".replace(SVG_NS, ""))
    assert re.search(r"https?://|//cdn", (SVG_NS + " https://evil.example").replace(SVG_NS, ""))


def test_page_carries_detail_limit_from_erd_scope(monkeypatch):
    monkeypatch.setattr(erd_scope, "DETAIL_BELOW", 7)
    page = render_page(diagram())

    assert json.loads(data_block(page))["limits"] == {"detail_below": 7}
    assert "DETAIL_BELOW = 100" not in asset("erd.js") and not re.search(r"\b100\b(?!%)", asset("erd.js"))


# ---- command line and comment text ----

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

FIXTURES = Path(__file__).parent / "fixtures" / "models"
AW = "models/sqlserver/AdventureWorks2019"


def git(repo, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          cwd=repo, capture_output=True, check=True, text=True).stdout.strip()


SMALL = ("Person.AddressType.yaml", "HumanResources.Shift.yaml")


def small_model(root):
    """Two valid tables and a manifest: the checks run in milliseconds."""
    folder = root / AW
    folder.mkdir(parents=True)
    ids = []
    for name in SMALL:
        text = (FIXTURES / "sqlserver" / "AdventureWorks2019" / name).read_text(encoding="utf-8")
        (folder / name).write_text(text, encoding="utf-8")
        ids.append(yaml.safe_load(text)["id"])
    manifest = {"platform": "sqlserver", "prefix": "aw2019",
                "subject_areas": {"Person": [ids[0]], "HumanResources": [ids[1]]}}
    (folder / "model.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")


@pytest.fixture
def pr_repo(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q")
    small_model(tmp_path)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def full_repo(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q")
    shutil.copytree(FIXTURES / "sqlserver" / "AdventureWorks2019", tmp_path / AW)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def commit_head(repo):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "head")
    return git(repo, "rev-parse", "HEAD~1"), git(repo, "rev-parse", "HEAD")


def run_pr(repo, base, head, *extra):
    out, comment = repo / "out", repo / "comment.md"
    code = erd_html.main([base, head, "--out", str(out), "--comment-out", str(comment), *extra])
    return code, out, comment.read_text(encoding="utf-8")


def edit_column_type(repo, name="Person.AddressType.yaml", new="bigint"):
    path = repo / AW / name
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["attributes"][0]["physical"]["type"] = new
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


def test_preview_comment_variants():
    with_url = erd_html.preview_comment("https://x.example/pr/1/", None)
    assert with_url.startswith("<!-- erd-preview -->")
    assert "ERD preview: https://x.example/pr/1/" in with_url
    problem = erd_html.preview_comment(None, "No model files changed.")
    assert problem.startswith("<!-- erd-preview -->")
    assert "No ERD preview: No model files changed." in problem


def test_comment_strips_markup_from_problem():
    text = erd_html.preview_comment(None, "bad <img src=x onerror=1> a|b\nline\r\n2")

    assert "<" not in text.split("\n", 1)[1] and ">" not in text.split("\n", 1)[1]
    assert "|" not in text
    assert len(text.strip().splitlines()) == 2


def test_pr_with_no_model_change_builds_no_page(pr_repo):
    (pr_repo / "README.md").write_text("x", encoding="utf-8")
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "No model files changed." in comment and comment.startswith("<!-- erd-preview -->")


def test_pr_builds_one_file_page_with_url(full_repo):
    edit_column_type(full_repo)
    base, head = commit_head(full_repo)

    code, out, comment = run_pr(full_repo, base, head, "--url", "https://x.example/pr/2/")

    assert code == 0
    assert [p.name for p in out.iterdir()] == ["index.html"]
    assert "ERD preview: https://x.example/pr/2/" in comment
    assert "Person.AddressType" in (out / "index.html").read_text(encoding="utf-8")


def test_failing_validation_builds_no_page_and_says_why(pr_repo):
    path = pr_repo / AW / "Person.AddressType.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["kind"] = "nonsense<script>"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "No ERD preview" in comment and "Person.AddressType" in comment
    assert "<script" not in comment


def test_unparseable_yaml_builds_no_page(pr_repo):
    (pr_repo / AW / "Person.AddressType.yaml").write_text("a: [unclosed\n  - <b>", encoding="utf-8")
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "No ERD preview" in comment and "Person.AddressType" in comment and "<b>" not in comment


def test_pr_over_the_cap_builds_no_page_and_says_so(pr_repo, monkeypatch):
    monkeypatch.setattr(erd_scope, "HARD_CAP", 0)
    edit_column_type(pr_repo)
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "No ERD preview" in comment and "--model" in comment


def test_pr_over_the_warning_level_still_builds(pr_repo, monkeypatch):
    monkeypatch.setattr(erd_scope, "WARN_AT", 0)
    edit_column_type(pr_repo)
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert (out / "index.html").exists()


def test_unexpected_error_goes_into_the_comment_and_exits_0(pr_repo, monkeypatch):
    edit_column_type(pr_repo)
    base, head = commit_head(pr_repo)

    def boom(*a, **k):
        raise RuntimeError("bad <b>thing</b> in C:\\secret\\x.py")

    monkeypatch.setattr(erd_html, "build_diagram", boom)
    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "No ERD preview" in comment and "<b>" not in comment and "Traceback" not in comment


def test_comment_is_capped_and_reasons_are_truncated():
    problem = erd_html.reasons_text([f"models/x/T{i}.yaml: broken" for i in range(100)])

    assert "and 90 more" in problem
    assert len(erd_html.preview_comment(None, "x" * 100000)) <= 60000


@pytest.fixture
def browse_repo(tmp_path, monkeypatch):
    small_model(tmp_path)
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    return tmp_path


def browse(repo, *args):
    return erd_html.main(["--out", str(repo / "out"), *args])


def test_browse_whole_model_over_150_exits_2_without_allow_large(browse_repo, monkeypatch, capsys):
    monkeypatch.setattr(erd_scope, "WARN_AT", 1)

    assert browse(browse_repo, "--model", AW) == 2
    assert not (browse_repo / "out").exists()
    assert "--allow-large" in capsys.readouterr().err
    assert browse(browse_repo, "--model", AW, "--allow-large") == 0
    assert (browse_repo / "out" / "index.html").exists()


def test_browse_table_pattern_with_no_match_exits_2(browse_repo, capsys):
    assert browse(browse_repo, "--model", AW, "--table", "Nope.*") == 2
    assert not (browse_repo / "out").exists()
    assert "Nope" in capsys.readouterr().err


def test_browse_too_large_exits_2(browse_repo, monkeypatch, capsys):
    monkeypatch.setattr(erd_scope, "HARD_CAP", 1)

    assert browse(browse_repo, "--model", AW, "--allow-large") == 2
    assert not (browse_repo / "out").exists()


def test_browse_scope_flags_reach_the_diagram(browse_repo):
    captured = {}
    real = erd_html.build_diagram

    def spy(base, head, **kw):
        captured.update(kw)
        return real(base, head, **kw)

    erd_html.build_diagram = spy
    try:
        code = browse(browse_repo, "--model", AW, "--table", "Person.AddressType", "--area", "Person",
                      "--depth", "2")
    finally:
        erd_html.build_diagram = real
    scope = captured["scope"]

    assert code == 0
    assert (scope.model, scope.tables, scope.areas, scope.depth) == (AW, ("Person.AddressType",), ("Person",), 2)
    assert not scope.whole_model and not scope.changed
    page = (browse_repo / "out" / "index.html").read_text(encoding="utf-8")
    assert '"marks": []' in page or '"marks":[]' in page


def test_browse_model_alone_is_the_whole_model(browse_repo):
    captured = {}
    real = erd_html.build_diagram
    erd_html.build_diagram = lambda b, h, **kw: (captured.update(kw), real(b, h, **kw))[1]
    try:
        assert browse(browse_repo, "--model", AW) == 0
    finally:
        erd_html.build_diagram = real

    assert captured["scope"].whole_model


def test_no_mode_is_a_usage_error(browse_repo, capsys):
    with pytest.raises(SystemExit) as stop:
        erd_html.main(["--out", str(browse_repo / "out")])
    assert stop.value.code == 2


def test_comment_neutralises_links_mentions_and_images_from_an_error():
    error = erd_html._safe("KeyError: [x](http://evil) @bob ![i](http://e/a.png)")
    for problem in ("KeyError: [x](http://evil) @bob ![i](http://e/a.png) `tick", f"failed {error}"):
        text = erd_html.preview_comment(None, problem)
        outside = re.sub(r"`[^`]*`", "", text)
        assert "](" not in outside and "@bob" not in outside and "![" not in outside
        assert "`" not in outside
        assert text.startswith("<!-- erd-preview -->\n") and text.count("<!-- erd-preview -->") == 1


def test_unexpected_error_message_is_neutralised(pr_repo, monkeypatch):
    edit_column_type(pr_repo)
    base, head = commit_head(pr_repo)
    monkeypatch.setattr(erd_html, "build_diagram",
                        lambda *a, **k: (_ for _ in ()).throw(KeyError("[x](http://evil) @bob ![i](u)")))

    code, out, comment = run_pr(pr_repo, base, head)

    outside = re.sub(r"`[^`]*`", "", comment)
    assert code == 0 and "](" not in outside and "@bob" not in outside and "![" not in outside


def test_no_model_change_wins_over_an_invalid_head_model(pr_repo):
    path = pr_repo / AW / "Person.AddressType.yaml"
    path.write_text("a: [unclosed", encoding="utf-8")
    git(pr_repo, "add", "-A")
    git(pr_repo, "commit", "-q", "-m", "broken")
    (pr_repo / "README.md").write_text("x", encoding="utf-8")
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "No model files changed." in comment and "parse" not in comment


def test_base_side_parse_failure_builds_no_page(pr_repo):
    (pr_repo / AW / "Person.AddressType.yaml").write_text("a: [unclosed", encoding="utf-8")
    git(pr_repo, "add", "-A")
    git(pr_repo, "commit", "-q", "-m", "broken")
    (pr_repo / AW / "Person.AddressType.yaml").write_text("a: 1\n", encoding="utf-8")
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "base" in comment and "No ERD preview" in comment


def test_depth_in_pr_mode_builds_with_explicit_scope(pr_repo, monkeypatch):
    monkeypatch.setattr(erd_scope, "WARN_AT", 0)
    edit_column_type(pr_repo)
    base, head = commit_head(pr_repo)
    seen = {}
    real = erd_html.build_diagram
    monkeypatch.setattr(erd_html, "build_diagram", lambda b, h, **kw: (seen.update(kw), real(b, h, **kw))[1])

    code, out, comment = run_pr(pr_repo, base, head, "--depth", "2")

    assert seen["scope"] == erd_scope.Scope(changed=True, depth=2, allow_large=True)
    assert (out / "index.html").exists()


def test_comment_file_is_written_in_every_outcome(pr_repo):
    edit_column_type(pr_repo)
    base, head = commit_head(pr_repo)
    for args in ((base, head), (base, head, "--depth", "9"), (head, head), (".bad", head)):
        comment = pr_repo / "c.md"
        comment.unlink(missing_ok=True)
        code = erd_html.main([*args, "--out", str(pr_repo / "o"), "--comment-out", str(comment)])
        assert code == 0 and comment.read_text(encoding="utf-8").startswith("<!-- erd-preview -->")


def test_refs_that_could_be_options_are_a_problem_line_not_a_git_call(pr_repo, monkeypatch):
    calls = []
    monkeypatch.setattr(erd_html, "load_change", lambda *a: calls.append(a))

    code, out, comment = run_pr(pr_repo, ".x", "HEAD")

    assert code == 0 and not calls and not out.exists()
    assert "No ERD preview" in comment and "commit" in comment


def test_table_with_base_head_is_rejected(pr_repo):
    with pytest.raises(SystemExit) as stop:
        erd_html.main(["a" * 40, "b" * 40, "--table", "x", "--out", str(pr_repo / "o")])
    assert stop.value.code == 2


def test_long_comment_is_cut_on_a_line_boundary_without_an_open_code_span():
    text = erd_html.preview_comment(None, "`" + "x" * 100000 + "`")

    assert len(text) <= 60000 and text.count("`") % 2 == 0


def test_failed_render_leaves_no_out_folder(browse_repo, monkeypatch):
    monkeypatch.setattr(erd_html, "render_page", lambda d: (_ for _ in ()).throw(OSError("disk")))

    assert browse(browse_repo, "--model", AW, "--allow-large") == 2
    assert not (browse_repo / "out").exists()


def test_browse_reports_a_lineage_problem_on_stderr(browse_repo, monkeypatch, capsys):
    monkeypatch.setattr(erd_html, "LINEAGE", browse_repo / "missing.json")

    assert browse(browse_repo, "--model", AW, "--table", "Person.AddressType") == 0
    assert "lineage" in capsys.readouterr().err


def test_browse_does_not_hide_a_programming_error(browse_repo, monkeypatch):
    monkeypatch.setattr(erd_html, "build_diagram", lambda *a, **k: 1 / 0)

    with pytest.raises(ZeroDivisionError):
        browse(browse_repo, "--model", AW)


def test_text_only_change_says_there_is_nothing_to_draw(pr_repo):
    path = pr_repo / AW / "Person.AddressType.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["description"] = "A new description"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")  # file order matters to the diff
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "No ERD preview: No table, column or relationship changed, so there is nothing to draw." in comment
    assert "loads no tables" not in comment


def test_pr_page_over_the_size_limit_builds_no_page_and_says_so(pr_repo, monkeypatch):
    monkeypatch.setattr(erd_scope, "MAX_PAGE_BYTES", 1000)
    edit_column_type(pr_repo)
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "No ERD preview" in comment and "would be" in comment and "MB" in comment
    assert "limit" in comment and "--model" in comment
    assert "<" not in comment.split("\n", 1)[1]


def test_browse_page_over_the_size_limit_exits_2_without_a_page(browse_repo, monkeypatch, capsys):
    monkeypatch.setattr(erd_scope, "MAX_PAGE_BYTES", 1000)

    assert browse(browse_repo, "--model", AW) == 2
    assert not (browse_repo / "out").exists()
    err = capsys.readouterr().err
    assert "would be" in err and "MB" in err and "limit" in err


def test_page_size_limit_is_20_mb():
    assert erd_scope.MAX_PAGE_BYTES == 20 * 1024 * 1024


EDITOR_CSP = {"default-src": ["'none'"], "script-src": ["'unsafe-inline'"], "style-src": ["'unsafe-inline'"],
              "connect-src": ["'self'"], "form-action": ["'none'"], "base-uri": ["'none'"]}


def test_editor_page_csp_allows_connect_src_self_and_nothing_else_new():
    page = erd_html.render_editor_page()

    meta = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', page).group(1)
    assert meta == ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                    "connect-src 'self'; form-action 'none'; base-uri 'none'")
    directives = {d.split()[0]: d.split()[1:] for d in meta.split(";") if d.strip()}
    assert directives == EDITOR_CSP


def test_editor_page_embeds_the_three_scripts_and_two_styles():
    page = erd_html.render_editor_page()

    assert "root.ErdLayout" in page  # layout.js
    assert "window.ErdViewer" in page  # erd.js
    assert "ERD editor script" in page  # editor.js
    assert "#panel" in page  # editor.css
    assert ".bar-title" in page  # erd.css
    assert page.index("root.ErdLayout") < page.index("window.ErdViewer") < page.index("ERD editor script")
    assert '<div id="editor"><aside id="panel"></aside><main id="erd"></main></div>' in page


def test_editor_page_has_no_data_slot_and_no_unreplaced_placeholders():
    page = erd_html.render_editor_page()

    assert 'id="erd-data"' not in page
    assert not re.search(r"\{\{[A-Z]+\}\}", page)
    assert page.startswith("<!DOCTYPE html>")


def test_viewer_page_unchanged():
    page = render_page(diagram())

    assert page.count('<script type="application/json" id="erd-data">') == 1
    meta = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', page).group(1)
    assert meta == ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                    "form-action 'none'; base-uri 'none';")
    assert "connect-src" not in page


def test_embed_json_refuses_nan_and_infinity_rather_than_writing_invalid_json():
    for value in (float("inf"), float("-inf"), float("nan")):
        with pytest.raises(ValueError):
            erd_html.embed_json({"x": [value, 0]})
