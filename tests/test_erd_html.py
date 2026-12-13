import json
import re

from tools import erd_html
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


def data_block(page):
    m = re.search(r'<script type="application/json" id="erd-data">(.*?)</script>', page, re.S)
    return m.group(1)


def test_page_has_no_remote_references():
    page = render_page(diagram())
    outside = page.replace(data_block(page), "")

    assert not re.search(r"https?://|//cdn", page)
    assert not re.search(r"\b(src|href)\s*=", outside)
    assert "@import" not in outside and "url(" not in outside


def test_hostile_names_cannot_close_the_data_script():
    d = diagram()
    page = render_page(d)

    raw = data_block(page)
    assert json.loads(raw) == d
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


def test_page_inlines_layout_and_renderer_in_one_script_and_sets_csp():
    page = render_page(diagram())

    assert "ErdLayout" in page and page.index("root.ErdLayout") < page.index('JSON.parse(document.getElementById')
    assert page.count("<script") == 2
    assert ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; "
            "script-src 'unsafe-inline'; style-src 'unsafe-inline';\">") in page
    assert "img-src" not in page
