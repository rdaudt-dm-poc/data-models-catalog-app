"""The ErdViewer API of erd.js, run under node with a small DOM stub (tests/erd_dom_stub.js)."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
ASSETS = (ROOT / "tools" / "erd_assets").as_posix()
STUB = (Path(__file__).parent / "erd_dom_stub.js").as_posix()

# Same rule as test_erd_layout_js.py: locally a missing node skips, in CI it must fail.
pytestmark = pytest.mark.skipif(shutil.which("node") is None and not os.environ.get("CI"),
                                reason="node is not installed")

HEADER = f"""
const {{ load, find }} = require({json.dumps(STUB)});
const {{ root, clock }} = load({json.dumps(ASSETS)});
const V = window.ErdViewer;
const node = id => ({{ id, name: id, kind: 'table', status: 'unchanged', columns: [{{ name: 'c', type: 'int', status: 'unchanged' }}] }});
const model = (ids, extra) => Object.assign({{ key: 'm', nodes: ids.map(node), edges: [], changed: [], areas: {{}},
  index: ids.map(id => ({{ id, name: id }})) }}, extra || {{}});
const diagram = (ids, extra, title) => ({{ title: title || 't', notes: [], models: [model(ids, extra)] }});
const svg = () => find(root, e => e.tag === 'svg')[0];
const drawn = () => find(root, e => e.attrs.class === 'nodes')[0].children;
const selects = () => find(root, e => e.tag === 'select');
const input = () => find(root, e => e.tag === 'input')[0];
const world = () => find(root, e => e.attrs.class === 'world')[0].attrs.transform;
const dragNode = (i, dx, finish) => {{
  const g = drawn()[i];
  g.fire('pointerdown', {{ clientX: 100, clientY: 100, pointerId: 1 }});
  svg().fire('pointermove', {{ clientX: 100 + dx, clientY: 100 }});
  if (finish !== false) svg().fire('pointerup', {{}});
}};
"""


def run(script: str):
    done = subprocess.run(["node", "-e", HEADER + script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_keep_view_keeps_the_chrome_objects_search_text_and_positions():
    out = run("""
    V.setDiagram(diagram(['a', 'b']), { keepView: true });
    V.setPositions({ a: [500, 600] });
    const bar = root.children[0], box = input(), sel = selects()[0], stage = find(root, e => e.attrs.class === 'stage')[0];
    box.value = 'fo';
    V.setDiagram(diagram(['a', 'b', 'c'], null, 'new title'), { keepView: true });
    console.log(JSON.stringify({
      sameBar: root.children[0] === bar, sameInput: input() === box, sameSelect: selects()[0] === sel,
      sameStage: find(root, e => e.attrs.class === 'stage')[0] === stage, query: input().value,
      title: bar.children[0].textContent, pos: V.getPositions(), n: drawn().length,
      transform: drawn()[0].attrs.transform }));
    """)
    assert out["sameBar"] and out["sameInput"] and out["sameSelect"] and out["sameStage"]
    assert out["query"] == "fo" and out["title"] == "new title"
    assert out["pos"] == {"a": [500, 600]}
    assert out["n"] == 3 and out["transform"] == "translate(500 600)"


def test_keep_view_keeps_pan_zoom_layout_and_selection():
    out = run("""
    V.setDiagram(diagram(['a', 'b']), { keepView: true });
    svg().fire('wheel', { deltaY: -1, clientX: 10, clientY: 10 });
    selects()[1].value = 'grid'; selects()[1].fire('change');
    const view = world();
    drawn()[1].fire('pointerdown', { clientX: 5, clientY: 5, pointerId: 1 }); svg().fire('pointerup', {});
    V.setDiagram(diagram(['a', 'b', 'c']), { keepView: true });
    console.log(JSON.stringify({ view, after: world(), layout: selects()[1].value,
      selected: drawn().filter(g => /selected/.test(g.attrs.class)).length }));
    """)
    assert out["after"] == out["view"]
    assert out["layout"] == "grid" and out["selected"] == 1


def test_unknown_and_non_finite_positions_are_ignored():
    out = run("""
    V.setDiagram(diagram(['a', 'b']), { keepView: true });
    V.setPositions({ zz: [1, 2], a: [NaN, 1], b: [1, Infinity], c: ['1', 2], a2: [1] });
    const none = V.getPositions();
    V.setPositions({ a: [3, 4], zz: [1, 2] });
    console.log(JSON.stringify({ none, some: V.getPositions() }));
    """)
    assert out["none"] == {} and out["some"] == {"a": [3, 4]}


def test_on_move_fires_once_trailing_after_500ms():
    out = run("""
    const calls = [];
    V.onMove(p => calls.push(p));
    V.setDiagram(diagram(['a', 'b']), { keepView: true });
    dragNode(0, 50); clock.advance(300); dragNode(1, 60);
    const early = calls.length;
    clock.advance(499); const almost = calls.length;
    clock.advance(1);
    console.log(JSON.stringify({ early, almost, calls }));
    """)
    assert out["early"] == 0 and out["almost"] == 0
    assert len(out["calls"]) == 1 and sorted(out["calls"][0]) == ["a", "b"]


def test_a_diagram_during_a_drag_waits_for_it_to_end():
    out = run("""
    V.setDiagram(diagram(['a', 'b']), { keepView: true });
    dragNode(0, 40, false);
    V.setDiagram(diagram(['a', 'b', 'c']), { keepView: true });
    V.setDiagram(diagram(['a', 'b', 'c', 'd']), { keepView: true });
    const during = drawn().length;
    svg().fire('pointerup', {});
    console.log(JSON.stringify({ during, after: drawn().length, pos: Object.keys(V.getPositions()) }));
    """)
    assert out["during"] == 2 and out["after"] == 4 and out["pos"] == ["a"]


def test_the_show_filter_keeps_user_places_also_of_hidden_tables():
    out = run("""
    const calls = [];
    V.onMove(p => calls.push(Object.keys(p).sort()));
    V.setDiagram(diagram(['a', 'b', 'z'], { changed: ['a'], default: ['a'] }), { keepView: true });
    V.setPositions({ a: [1, 2], b: [3, 4], z: [5, 6] });
    clock.advance(600); calls.length = 0;
    selects()[0].value = 'changed'; selects()[0].fire('change'); clock.advance(600);
    const hidden = { pos: V.getPositions(), drawn: drawn().length, calls: calls.slice() };
    selects()[0].value = 'all'; selects()[0].fire('change'); clock.advance(600);
    const back = drawn().map(g => g.attrs.transform);
    console.log(JSON.stringify({ hidden, back, pos: V.getPositions(), calls }));
    """)
    assert out["hidden"]["drawn"] == 1 and out["hidden"]["calls"] == []
    assert out["hidden"]["pos"] == {"a": [1, 2], "b": [3, 4], "z": [5, 6]}
    assert out["back"] == ["translate(1 2)", "translate(3 4)", "translate(5 6)"]
    assert out["calls"] == []


def test_set_default_scope_chooses_the_show_filter_of_a_new_diagram():
    out = run("""
    const d = () => diagram(['a', 'b'], { changed: ['a'], default: ['a'] });
    V.setDiagram(d(), { keepView: true });
    const plain = selects()[0].value;
    V.setDefaultScope('all');
    V.setDiagram(Object.assign(d(), { models: [model(['a', 'b'], { key: 'other', changed: ['a'], default: ['a'] })] }),
                 { keepView: true });
    console.log(JSON.stringify({ plain, chosen: selects()[0].value, drawn: drawn().length }));
    """)
    assert out["plain"] == "neighbours"
    assert out["chosen"] == "all" and out["drawn"] == 2


def test_clearing_user_positions_reaches_on_move_on_every_path():
    out = run("""
    const calls = [];
    V.onMove(p => calls.push(Object.keys(p).length));
    const two = () => ({ title: 't', notes: [], models: [model(['a', 'b'], { key: 'm1', changed: ['a'], default: ['a'] }),
                                                           model(['x', 'y'], { key: 'm2' })] });
    V.setDiagram(two(), { keepView: true });
    const seen = {};
    const place = () => { V.setPositions({ a: [9, 9] }); clock.advance(600); calls.length = 0; };
    // selects: 0 model, 1 "Show" scope, 2 layout
    place(); selects()[1].value = 'all'; selects()[1].fire('change'); clock.advance(600); seen.scope = calls.slice();
    place(); selects()[2].value = 'grid'; selects()[2].fire('change'); clock.advance(600); seen.layout = calls.slice();
    // goTo: a hit outside the default scope widens it and re-lays out
    selects()[1].value = 'neighbours'; selects()[1].fire('change'); clock.advance(600); calls.length = 0;
    place(); input().value = 'b'; input().fire('input');
    find(root, e => e.attrs.class === 'result')[0].fire('click'); clock.advance(600); seen.goto = calls.slice();
    // model switch
    place(); selects()[0].value = '1'; selects()[0].fire('change'); clock.advance(600); seen.model = calls.slice();
    console.log(JSON.stringify(seen));
    """)
    # The "Show" filter and a search that widens it keep user places (nothing to report);
    # a new layout and a model switch clear them and say so.
    assert out == {"scope": [], "layout": [0], "goto": [], "model": [0]}


def test_a_since_mark_is_drawn_on_the_node_label_and_the_column_row():
    out = run("""
    const n = node('a');
    n.since = 'changed'; n.columns[0].since = 'added';
    const plain = node('b'); plain.since = 'bogus';
    V.setDiagram({ title: 't', notes: [], models: [model([], { nodes: [n, plain], index: [{ id: 'a', name: 'a' }, { id: 'b', name: 'b' }] })] });
    const texts = g => find(g, e => e.tag === 'text').map(e => e.textContent);
    drawn()[0].fire('pointerdown', { clientX: 5, clientY: 5, pointerId: 1 }); svg().fire('pointerup', {});
    console.log(JSON.stringify({ a: texts(drawn()[0]), b: texts(drawn()[1]),
      side: find(root, e => /side/.test(e.attrs.class || '')).map(e => e.textContent).join('|') }));
    """)
    assert out["a"][0] == "◆ a"
    assert out["a"][1].startswith("◆ ") and out["a"][1].endswith("c  int")
    assert not any("◆" in t for t in out["b"])
    assert "since your last save: changed" in out["side"]


def test_data_classification_is_drawn_as_text_and_never_as_no_personal_data():
    out = run("""
    const mk = (name, tag) => ({ name, type: 'int', status: 'unchanged', tag });
    const n = node('a');
    n.level = 'Restricted';
    n.columns = [mk('pub', { level: 'Public', category: null }), mk('mail', { level: 'Confidential', category: 'Contact' }),
                 mk('card', { level: 'Restricted', category: 'PaymentCard' }), mk('fresh', null),
                 { name: 'gone', type: 'int', status: 'removed', tag: null }];
    const withCatalog = { title: 't', notes: [], catalog: { exported_at: '2026-12-28' },
                          models: [model([], { nodes: [n], index: [{ id: 'a', name: 'a' }] })] };
    V.setDiagram(withCatalog);
    const texts = g => find(g, e => e.tag === 'text').map(e => e.textContent);
    const cols = texts(drawn()[0]);
    drawn()[0].fire('pointerdown', { clientX: 5, clientY: 5, pointerId: 1 }); svg().fire('pointerup', {});
    const side = find(root, e => /side/.test(e.attrs.class || '')).map(e => e.textContent).join('|');
    const legend = find(root, e => e.attrs.class === 'legend')[0].textContent;
    V.setDiagram({ title: 't', notes: [], catalog: null, models: [model(['b'])] });
    const none = find(root, e => e.attrs.class === 'legend')[0].textContent;
    console.log(JSON.stringify({ cols, side, legend, none, plain: texts(drawn()[0]) }));
    """)
    cols = out["cols"]
    assert cols[0].endswith("[Restricted]")                      # the table's highest level
    assert cols[1].endswith("pub  int")                          # Public and Internal stay quiet
    assert cols[2].endswith("[Confidential · Contact]") and cols[3].endswith("[Restricted · PaymentCard]")
    assert cols[4].endswith("[?]")                               # not catalogued
    assert not any("gone" in c and "[" in c for c in cols)       # a removed column carries no tag
    assert "mail: Confidential · Contact" in out["side"] and "fresh: not catalogued" in out["side"]
    assert "exported 2026-12-28" in out["legend"]
    assert "No data catalog" in out["none"] and not any("[" in t for t in out["plain"])
