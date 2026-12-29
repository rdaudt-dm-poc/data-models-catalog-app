"""Structure and data checks for docs/system-design.html (standard library only)."""
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
PAGE = DOCS / "system-design.html"

SUBSECTIONS = {
    4: range(1, 9), 5: range(1, 2), 7: range(1, 5), 8: range(1, 5), 10: range(1, 4),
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
    ids = [f"s{n}" for n in range(1, 15)]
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


def test_top_level_sections_are_numbered_in_order():
    # the primer has unnumbered h2 headings; the design sections are 1-14, the FAQ follows with 1-19 and the tour steps with 1-11
    numbers = [int(m.group(1)) for tag, text in load_page().headings if tag == "h2" and (m := re.match(r"(\d+)\.", text))]
    assert numbers == list(range(1, 15)) + list(range(1, 20)) + list(range(1, 12))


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


def safe_json_for_script(obj) -> str:
    """The rule for data blocks: serialise, then escape <, > and & so a block can never close its tag."""
    return (json.dumps(obj).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def life_of_change():
    return load_page().json_blocks["data-life-of-change"]


def test_life_of_change_data_valid():
    info = load_page()
    d = life_of_change()
    parts = {p["id"] for p in d["participants"]}
    assert parts == {"U", "A", "W", "G", "C", "D"}
    assert [s["n"] for s in d["steps"]] == list(range(1, 8))
    for m in d["messages"]:
        assert m["from"] in parts and m["to"] in parts, m
        assert m["step"] in {s["n"] for s in d["steps"]}, m
        assert m["kind"] in ("call", "result", "notification"), m
        assert m["text"].strip()
    for s in d["steps"]:
        assert any(m["step"] == s["n"] for m in d["messages"]), f"step {s['n']} has no message"
        assert s["anchor"] in info.ids, s


def test_section6_list_matches_steps():
    html = PAGE.read_text(encoding="utf-8")
    sec = html[html.index('<section id="s6">'):html.index('<section id="s7">')]
    items = re.findall(r'<li id="(s6-step-\d)">\s*<strong>([^<]+?)\.?</strong>', sec)
    assert [(i, t.strip(".").strip()) for i, t in items] == [
        (s["anchor"], s["title"]) for s in life_of_change()["steps"]
    ]


def test_data_text_is_inert():
    nasty = {"text": "</script><b>x & y"}
    assert "<" not in safe_json_for_script(nasty) and json.loads(safe_json_for_script(nasty)) == nasty
    html = PAGE.read_text(encoding="utf-8")
    for m in re.finditer(r'<script type="application/json"[^>]*>(.*?)</script>', html, re.S):
        assert "</" not in m.group(1) and "<" not in m.group(1)


def test_text_equivalent_matches_messages():
    html = PAGE.read_text(encoding="utf-8")
    sec = html[html.index('<section id="s6">'):html.index('<section id="s7">')]
    assert sec.count("data-msg=") == len(life_of_change()["messages"])


FLOW_BLOCKS = ("data-context", "data-erd-editor")


def test_flow_data_valid():
    info = load_page()
    for name in FLOW_BLOCKS:
        d = info.json_blocks[name]
        ids = [n["id"] for n in d["nodes"]]
        assert len(ids) == len(set(ids)), name
        groups = {g["id"] for g in d.get("groups", [])}
        for n in d["nodes"]:
            assert n["detail"].strip() and n["label"].strip(), n
            assert n["section"] in info.ids, n
            assert n.get("group", None) is None or n["group"] in groups, n
        for e in d["edges"]:
            assert e["from"] in ids and e["to"] in ids, e


def test_flow_text_equivalent_matches_edges():
    html = PAGE.read_text(encoding="utf-8")
    info = load_page()
    for name in FLOW_BLOCKS:
        m = re.search(rf'<details class="textual" data-flow="{name}">(.*?)</details>', html, re.S)
        assert m, name
        assert m.group(1).count("data-edge=") == len(info.json_blocks[name]["edges"]), name


def test_filterable_tables_marked():
    html = PAGE.read_text(encoding="utf-8")
    for sid in ("s5", "s7", "s10-3", "s14"):
        start = html.index(f'<section id="{sid}">')
        m = re.compile(r"<table[^>]*>").search(html, start)
        assert m and "data-filterable" in m.group(0), f"first table in {sid} is not filterable"
        assert "<thead>" in html[m.end():m.end() + 20], sid


def test_page_describes_the_deployment_configuration_and_is_not_stale():
    text = PAGE.read_text(encoding="utf-8")
    for word in ("config/project.yaml", "tools.configure", "--check", "--render-rulesets", "APP_SLUG",
                 "da-logins.sh", "docs/adopting.md", "v0.12.0"):
        assert word in text, word
    assert "v0.9.0" not in text.split("Status as of", 1)[1][:80]
    assert "listed as <code>da</code> in <code>config/people.yaml</code>" not in text
    assert "Replace it" not in text  # the notify workflows no longer hold a login


def test_every_file_of_the_models_repository_config_folders_has_a_described_row():
    import json
    text = PAGE.read_text(encoding="utf-8")
    table = text.split('id="s4-8"', 1)[1].split("</section>", 1)[0]
    files = json.loads((Path(__file__).parent / "fixtures" / "models_repo_files.json").read_text(encoding="utf-8"))
    for path in files:
        row = table.split(f"<tr><td><code>{path}</code></td>", 1)
        assert len(row) == 2, path
        assert len(row[1].split("</tr>", 1)[0]) > 60, f"{path} has no real description"


def test_every_file_of_the_app_repository_has_a_described_row():
    import json
    text = PAGE.read_text(encoding="utf-8")
    table = text.split('id="s5-1"', 1)[1].split("</section>", 1)[0]
    files = json.loads((Path(__file__).parent / "fixtures" / "app_repo_files.json").read_text(encoding="utf-8"))
    for path in files:
        import re
        row = re.split(rf"(?:<td>|<br>)<code>{re.escape(path)}</code>", table, maxsplit=1)
        assert len(row) == 2, path
        assert len(row[1].split("</tr>", 1)[0]) > 40, f"{path} has no real description"


def test_the_app_file_map_lists_every_tracked_tool_and_test_file():
    import subprocess
    text = PAGE.read_text(encoding="utf-8")
    table = text.split('id="s5-1"', 1)[1].split("</section>", 1)[0]
    root = Path(__file__).parent.parent
    tracked = subprocess.run(["git", "ls-files", "tools", "tests", "authoring", ".github", "config", "docs"],
                             cwd=root, capture_output=True, text=True).stdout.split()
    skip = ("tests/fixtures/", "docs/superpowers/", "tools/erd_assets/", "tests/__pycache__")
    missing = [f for f in tracked if not f.startswith(skip) and f"<code>{f}</code>" not in table]
    assert not missing, missing


def test_the_tour_player_matches_the_written_steps():
    import json
    text = PAGE.read_text(encoding="utf-8")
    data = json.loads(re.search(r'<script type="application/json" id="data-tour">(.*?)</script>', text, re.S).group(1))
    titles = [s["title"] for s in data["steps"]]
    written = re.findall(r'<section id="t(\d+)" class="tour-step">.*?<h2>\d+\. (.*?)<a class="anchor"', text, re.S)
    assert [t for _, t in written] == titles, "the player and the written steps must tell the same story"
    scenes = {s["scene"] for s in data["steps"]}
    for scene in scenes:
        assert f"{scene}:" in text.split("var SCENES = {", 1)[1].split("};", 1)[0], scene
    assert 'data-widget="tour"' in text and 'data-source="data-tour"' in text

