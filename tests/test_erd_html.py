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


@pytest.fixture
def pr_repo(tmp_path, monkeypatch):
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


def test_pr_builds_one_file_page_with_url(pr_repo):
    edit_column_type(pr_repo)
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head, "--url", "https://x.example/pr/2/")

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
    monkeypatch.setattr(erd_scope, "HARD_CAP", 3)
    edit_column_type(pr_repo)
    base, head = commit_head(pr_repo)

    code, out, comment = run_pr(pr_repo, base, head)

    assert code == 0 and not out.exists()
    assert "No ERD preview" in comment and "--model" in comment


def test_pr_over_the_warning_level_still_builds(pr_repo, monkeypatch):
    monkeypatch.setattr(erd_scope, "WARN_AT", 1)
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
    shutil.copytree(FIXTURES, tmp_path / "models")
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    return tmp_path


def browse(repo, *args):
    return erd_html.main(["--out", str(repo / "out"), *args])


def test_browse_whole_model_over_150_exits_2_without_allow_large(browse_repo, monkeypatch, capsys):
    monkeypatch.setattr(erd_scope, "WARN_AT", 5)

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
    monkeypatch.setattr(erd_scope, "HARD_CAP", 5)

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
        code = browse(browse_repo, "--model", AW, "--table", "Person.Address", "--area", "Person",
                      "--depth", "2")
    finally:
        erd_html.build_diagram = real
    scope = captured["scope"]

    assert code == 0
    assert (scope.model, scope.tables, scope.areas, scope.depth) == (AW, ("Person.Address",), ("Person",), 2)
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
