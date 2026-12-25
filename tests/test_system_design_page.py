"""Structure and data checks for docs/system-design.html (standard library only)."""
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
PAGE = DOCS / "system-design.html"
MARKDOWN = DOCS / "system-design.md"

SUBSECTIONS = {
    4: range(1, 8), 7: range(1, 5), 8: range(1, 4), 10: range(1, 4), 14: range(1, 3),
}


@dataclass
class PageInfo:
    ids: list = field(default_factory=list)
    hrefs: list = field(default_factory=list)
    external_refs: list = field(default_factory=list)
    json_blocks: dict = field(default_factory=dict)
    widgets: list = field(default_factory=list)
    headings: list = field(default_factory=list)  # (tag, text)
    scripts: list = field(default_factory=list)  # text of executable scripts
    text: str = ""


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.info = PageInfo()
        self._script = None  # (id, type, [chunks])
        self._heading = None  # [tag, [chunks]]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.info.ids.append(a["id"])
        if tag == "a" and a.get("href", "").startswith("#") and len(a["href"]) > 1:
            self.info.hrefs.append(a["href"][1:])
        if tag in ("script", "link", "img"):
            ref = a.get("src") or a.get("href") or ""
            if ref.startswith(("http:", "https:", "//")):
                self.info.external_refs.append(ref)
        if "data-widget" in a:
            self.info.widgets.append(a["data-widget"])
        if tag == "script":
            self._script = (a.get("id"), a.get("type", ""), [])
        if tag in ("h2", "h3"):
            self._heading = [tag, []]

    def handle_endtag(self, tag):
        if tag == "script" and self._script:
            sid, stype, chunks = self._script
            body = "".join(chunks)
            if stype == "application/json":
                self.info.json_blocks[sid] = json.loads(body)
            else:
                self.info.scripts.append(body)
            self._script = None
        if tag in ("h2", "h3") and self._heading:
            text = " ".join("".join(self._heading[1]).split())
            self.info.headings.append((self._heading[0], text))
            self._heading = None

    def handle_data(self, data):
        if self._script:
            self._script[2].append(data)
            return
        self.info.text += data
        if self._heading:
            self._heading[1].append(data)


def load_page() -> PageInfo:
    parser = _Parser()
    parser.feed(PAGE.read_text(encoding="utf-8"))
    return parser.info


def expected_section_ids():
    ids = [f"s{n}" for n in range(1, 16)]
    for n, rng in SUBSECTIONS.items():
        ids += [f"s{n}-{m}" for m in rng]
    return ids


def test_all_sections_present():
    info = load_page()
    for sid in expected_section_ids():
        assert info.ids.count(sid) == 1, f"{sid} should appear exactly once"
    assert len(info.ids) == len(set(info.ids)), "duplicate ids"


def test_internal_links_resolve():
    info = load_page()
    missing = sorted({h for h in info.hrefs if h not in info.ids})
    assert not missing, f"links to missing ids: {missing}"


def test_no_network_references():
    assert load_page().external_refs == []


def test_headings_match_markdown_titles():
    wanted = []
    for line in MARKDOWN.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(##|###) (.+)$", line)
        if m:
            wanted.append((("h2" if m.group(1) == "##" else "h3"), m.group(2).replace("`", "").strip()))
    assert load_page().headings == wanted


def test_every_heading_has_an_anchor_link():
    html = PAGE.read_text(encoding="utf-8")
    for sid in expected_section_ids():
        pattern = rf'<section id="{sid}">\s*<h[23]>[^<]*(?:<code>[^<]*</code>[^<]*)*<a class="anchor" href="#{sid}"'
        assert re.search(pattern, html), f"no anchor link on the heading of {sid}"


def test_shell_defines_widget_registry():
    scripts = "\n".join(load_page().scripts)
    assert "window.SD" in scripts and "register" in scripts
    assert "data-widget" in scripts


def test_shell_controls_present():
    info = load_page()
    assert "theme-toggle" in info.ids and "toc" in info.ids


def test_search_control_present():
    info = load_page()
    assert "search" in info.ids and "search-results" in info.ids
    assert "SD.search" in "\n".join(info.scripts)
