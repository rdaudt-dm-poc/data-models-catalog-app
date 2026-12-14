import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

LAYOUT = (Path(__file__).parent.parent / "tools" / "erd_assets" / "layout.js").as_posix()

# Locally a missing node skips these tests; in CI a missing node must fail, not hide as a skip.
pytestmark = pytest.mark.skipif(shutil.which("node") is None and not os.environ.get("CI"),
                                reason="node is not installed")


def test_node_is_available_in_ci():
    if os.environ.get("CI"):
        assert shutil.which("node"), "node is required to run the layout tests in CI but was not found on PATH"


def run(script: str, timeout: int = 30):
    code = f'const L = require({json.dumps(LAYOUT)});\n' + script
    done = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=timeout)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def overlaps(pos):
    boxes = list(pos.values())
    found = 0
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]:
                found += 1
    return found


def test_all_layouts_position_every_node_without_overlap():
    script = """
    const nodes = ['a','b','c','d','e'].map(id => ({id, w: 160, h: 60 + id.charCodeAt(0)}));
    const edges = [{from:'a',to:'b'},{from:'b',to:'c'},{from:'a',to:'c'}];
    const areas = {Sales: ['a','b'], HR: ['c']};
    console.log(JSON.stringify({
      LR: L.layered(nodes, edges, 'LR'), TB: L.layered(nodes, edges, 'TB'),
      grid: L.grid(nodes), area: L.byArea(nodes, areas)}));
    """
    out = run(script)
    for name, pos in out.items():
        assert sorted(pos) == ["a", "b", "c", "d", "e"], name
        assert overlaps(pos) == 0, name
        for box in pos.values():
            assert all(isinstance(box[k], (int, float)) for k in "xywh"), name


def test_layered_ranks_follow_edges_left_to_right_and_top_down():
    out = run("""
    const nodes = ['a','b','c'].map(id => ({id, w: 100, h: 50}));
    const edges = [{from:'a',to:'b'},{from:'b',to:'c'}];
    console.log(JSON.stringify({lr: L.layered(nodes, edges, 'LR'), tb: L.layered(nodes, edges, 'TB')}));
    """)
    assert out["lr"]["a"]["x"] < out["lr"]["b"]["x"] < out["lr"]["c"]["x"]
    assert out["tb"]["a"]["y"] < out["tb"]["b"]["y"] < out["tb"]["c"]["y"]


def test_cycle_and_self_reference_terminate():
    out = run("""
    const nodes = ['a','b','s'].map(id => ({id, w: 100, h: 50}));
    const edges = [{from:'a',to:'b'},{from:'b',to:'a'},{from:'s',to:'s'},{from:'a',to:'missing'}];
    console.log(JSON.stringify({LR: L.layered(nodes, edges, 'LR'), TB: L.layered(nodes, edges, 'TB')}));
    """, timeout=10)
    for pos in out.values():
        assert sorted(pos) == ["a", "b", "s"]
        assert overlaps(pos) == 0


def test_empty_input_and_missing_sizes():
    out = run("""
    console.log(JSON.stringify({e: L.layered([], [], 'LR'), g: L.grid([]), a: L.byArea([], {}),
      d: L.grid([{id: 'x'}])}));
    """)
    assert out["e"] == {} and out["g"] == {} and out["a"] == {}
    assert out["d"]["x"]["w"] > 0 and out["d"]["x"]["h"] > 0


def test_500_node_chain_and_cycles_finish_quickly_without_overlap():
    out = run("""
    const nodes = []; const edges = [];
    for (let i = 0; i < 500; i++) { nodes.push({id: 'n' + i, w: 160, h: 90});
      if (i > 0) edges.push({from: 'n' + (i - 1), to: 'n' + i});          // one 500-deep chain
      if (i > 5 && i % 3 === 0) edges.push({from: 'n' + i, to: 'n' + (i - 5)}); // many cycles
      if (i % 50 === 0) edges.push({from: 'n' + i, to: 'n' + i}); }
    const areas = {A: nodes.slice(0, 250).map(n => n.id)};
    const t = Date.now();
    const r = {LR: L.layered(nodes, edges, 'LR'), TB: L.layered(nodes, edges, 'TB'), grid: L.grid(nodes),
               area: L.byArea(nodes, areas)};
    console.log(JSON.stringify({ms: Date.now() - t, r}));
    """, timeout=20)
    assert out["ms"] < 2000
    for name, pos in out["r"].items():
        assert len(pos) == 500, name
        assert overlaps(pos) == 0, name
    lr = out["r"]["LR"]
    assert lr["n0"]["x"] < lr["n100"]["x"] < lr["n499"]["x"]  # the chain really is ranked deep


def test_byarea_puts_unlisted_nodes_somewhere():
    out = run("""
    const nodes = ['a','b','c'].map(id => ({id, w: 100, h: 50}));
    console.log(JSON.stringify(L.byArea(nodes, {X: ['a', 'ghost']})));
    """)
    assert sorted(out) == ["a", "b", "c"] and overlaps(out) == 0


def test_visible_scopes():
    out = run("""
    const m = {nodes: ['a','b','c','d'].map(id => ({id, kind: 'table'})), changed: ['a'], default: ['a', 'b'],
      edges: [{from:'b',to:'a'},{from:'c',to:'d'}]};
    console.log(JSON.stringify({changed: L.visible(m, 'changed'), hop: L.visible(m, 'neighbours'),
      all: L.visible(m, 'all'), def: L.defaultScope(m), none: L.defaultScope({changed: []})}));
    """)
    assert out["changed"] == ["a"]
    assert out["hop"] == ["a", "b"]
    assert out["all"] == ["a", "b", "c", "d"]
    assert out["def"] == "neighbours" and out["none"] == "all"


def test_neighbours_scope_reads_model_default_not_the_edges():
    out = run("""
    const m = {nodes: ['a','b','c'].map(id => ({id, kind: 'table'})), changed: ['a'], default: ['a', 'c'],
      edges: [{from:'b',to:'a'}]};
    const bare = {nodes: m.nodes, changed: ['a'], edges: m.edges};
    console.log(JSON.stringify({n: L.visible(m, 'neighbours'), bare: L.visible(bare, 'neighbours')}));
    """)
    assert out["n"] == ["a", "c"]  # the page's own default set, in node order
    assert out["bare"] == ["a"]  # no default in the data: only what changed


def test_search_lists_not_loaded_entries():
    out = run("""
    const m = {nodes: [{id: 'a', name: 'dbo.Customer', kind: 'table'}, {id: 'st', name: 'dbo.Stub', kind: 'stub'}],
      index: [{id: 'a', name: 'dbo.Customer', area: 'Sales'}, {id: 'z', name: 'dbo.CustomerAddress', area: ''},
              {id: 'st', name: 'dbo.Stub', area: ''}]};
    console.log(JSON.stringify({c: L.search(m, 'CUSTOMER'), s: L.search(m, 'stub'), none: L.search(m, ''), nope: L.search(m, 'zzz')}));
    """)
    assert [(r["id"], r["loaded"]) for r in out["c"]] == [("a", True), ("z", False)]
    assert out["s"][0]["loaded"] is False
    assert out["none"] == [] and out["nope"] == []


NASTY = ["__proto__", "constructor", "toString", "hasOwnProperty", "valueOf"]


def test_prototype_key_ids_do_not_break_layout_filters_or_search():
    out = run("""
    const names = %s;
    const nodes = names.map(id => ({id, w: 100, h: 50}));
    const edges = [];
    names.forEach((a, i) => { edges.push({from: a, to: names[(i + 1) %% names.length]}); edges.push({from: 'x', to: a}); });
    nodes.push({id: 'x', w: 100, h: 50});
    const model = {nodes: nodes.map(n => ({id: n.id, name: n.id, kind: 'table'})), edges, changed: ['__proto__'],
                   default: ['__proto__', 'constructor', 'valueOf', 'x'],
                   index: names.map(id => ({id, name: id, area: ''}))};
    const areas = {'__proto__': ['__proto__', 'toString'], constructor: ['constructor']};
    const res = {LR: L.layered(nodes, edges, 'LR'), TB: L.layered(nodes, edges, 'TB'), grid: L.grid(nodes),
                 area: L.byArea(nodes, areas)};
    const vis = {};
    ['changed', 'neighbours', 'all'].forEach(s => { vis[s] = L.visible(model, s); });
    console.log(JSON.stringify({res, vis, found: L.search(model, 'o')}));
    """ % json.dumps(NASTY))
    want = sorted(NASTY + ["x"])
    for name, pos in out["res"].items():
        assert sorted(pos) == want, name
        assert overlaps(pos) == 0, name
    assert out["vis"]["changed"] == ["__proto__"]
    assert sorted(out["vis"]["all"]) == want
    assert out["vis"]["neighbours"] == ["__proto__", "constructor", "valueOf", "x"]
    assert [r["id"] for r in out["found"]]  # search ran and found names containing "o"


def test_scope_options_disable_change_scopes_in_browse_mode():
    out = run("""
    console.log(JSON.stringify({browse: L.scopeOptions({changed: []}), pr: L.scopeOptions({changed: ['a']}),
      nochange: L.scopeOptions({})}));
    """)
    assert out["browse"] == {"changed": False, "neighbours": False, "all": True}
    assert out["pr"] == {"changed": True, "neighbours": True, "all": True}
    assert out["nochange"]["changed"] is False


def test_banner_text_explains_stubs():
    out = run("""
    const m = {scope: {description: 'changed + 1 hop', loaded: 35, total: 4812},
               nodes: [{id: 'a', kind: 'table'}, {id: 'b', kind: 'stub'}, {id: 'c', kind: 'stub'}, {id: 'd', kind: 'view'}]};
    console.log(JSON.stringify({stubs: L.bannerText(m, ['a', 'b', 'c', 'd']), none: L.bannerText(m, ['a', 'd']),
      lonely: L.bannerText({nodes: []}, [])}));
    """)
    assert out["stubs"] == "changed + 1 hop \u00b7 35 of 4,812 tables loaded \u00b7 showing 4 (2 shown only as outlines)"
    assert out["none"] == "changed + 1 hop \u00b7 35 of 4,812 tables loaded \u00b7 showing 2"
    assert out["lonely"] == "0 of 0 tables loaded \u00b7 showing 0"


def test_node_classes_use_the_whitelist_and_mark_stubs_dashed():
    out = run("""
    console.log(JSON.stringify({stub: L.nodeClass({kind: 'stub', status: 'unchanged'}, false),
      evil: L.nodeClass({kind: 'x"><b', status: 'evil" onclick="x'}, true),
      removed: L.nodeClass({kind: 'table', status: 'removed'}, false),
      proto: L.nodeClass({kind: 'table', status: '__proto__'}, false)}));
    """)
    assert out["stub"] == "node s-unchanged stub"
    assert out["evil"] == "node s-unchanged selected"
    assert out["removed"] == "node s-removed"
    assert out["proto"] == "node s-unchanged"


def test_impact_text_is_human():
    out = run("""
    console.log(JSON.stringify([L.impactText({name: 'v', kind: 'view', uses: true}),
      L.impactText({name: 'v', kind: 'view', uses: false}), L.impactText({name: 'v', kind: 'view'})]));
    """)
    assert out[0] == "v (view): uses this column"
    assert out[1] == out[2] == "v (view): downstream, not known to use it"


def test_banner_text_never_prints_nan():
    out = run("""
    const nodes = [{id: 'a', kind: 'table'}];
    const t = (scope) => L.bannerText({scope, nodes}, ['a']);
    console.log(JSON.stringify({str: t({description: 'd', loaded: 'x', total: 5}), nul: t({description: 'd', loaded: null, total: 5}),
      inf: t({description: 'd', loaded: 1, total: Infinity}), nan: t({description: 'd', loaded: NaN, total: 2}),
      ok: t({description: 'd', loaded: 1, total: 1234})}));
    """)
    assert out["str"] == "d \u00b7 ? of 5 tables loaded \u00b7 showing 1"
    assert out["nul"] == "d \u00b7 ? of 5 tables loaded \u00b7 showing 1"
    assert out["inf"] == "d \u00b7 1 of ? tables loaded \u00b7 showing 1"
    assert out["nan"] == "d \u00b7 ? of 2 tables loaded \u00b7 showing 1"
    assert out["ok"] == "d \u00b7 1 of 1,234 tables loaded \u00b7 showing 1"


def test_initial_view_stays_readable_and_centres_on_the_changes():
    out = run("""
    const box = (x, y) => ({x, y, w: 200, h: 100});
    const small = [box(0, 0), box(300, 0)];
    const tall = []; for (let i = 0; i < 30; i++) tall.push(box(0, i * 150));
    const wide = {w: 1000, h: 600};
    const a = L.viewFor(wide, small, []);
    const b = L.viewFor(wide, tall, []);
    const c = L.viewFor(wide, tall, [box(0, 2250)]);
    console.log(JSON.stringify({a, b, c, empty: L.viewFor(wide, [], []), zero: L.viewFor({w: 0, h: 0}, small, [])}));
    """)
    assert out["a"]["k"] == 1                      # small diagram: whole thing, no zoom-in past 1
    assert out["b"]["k"] == 0.6                    # tall, no changes: readable floor, anchored top-left
    assert out["b"]["x"] == 20 and out["b"]["y"] == 20
    assert out["c"]["k"] == 1                      # focus on the one changed table
    cx = out["c"]["x"] + (0 + 100) * out["c"]["k"]
    cy = out["c"]["y"] + (2250 + 50) * out["c"]["k"]
    assert abs(cx - 500) < 1 and abs(cy - 300) < 1   # changed table is in the middle of the view
    assert out["empty"] == {"x": 20, "y": 20, "k": 1} and out["zero"] == {"x": 20, "y": 20, "k": 1}


def test_exact_fit_ignores_the_readable_floor():
    out = run("""
    const tall = []; for (let i = 0; i < 30; i++) tall.push({x: 0, y: i * 150, w: 200, h: 100});
    console.log(JSON.stringify(L.viewFor({w: 1000, h: 600}, tall, [], true)));
    """)
    assert out["k"] < 0.2


def test_merge_positions_keeps_dragged_takes_layout_for_new_and_drops_gone():
    out = run("""
    const old = {a: {x: 5, y: 6}, gone: {x: 1, y: 1}};
    const nodes = [{id: 'a', w: 10, h: 20}, {id: 'b', w: 30, h: 40}];
    const lay = {a: {x: 100, y: 100, w: 1, h: 1}, b: {x: 7, y: 8, w: 30, h: 40}};
    console.log(JSON.stringify(L.mergePositions(old, nodes, lay)));
    """)
    assert out == {"a": {"x": 5, "y": 6, "w": 10, "h": 20}, "b": {"x": 7, "y": 8, "w": 30, "h": 40}}


def test_merge_positions_treats_proto_and_constructor_as_plain_ids():
    out = run("""
    const old = Object.create(null);
    old['__proto__'] = {x: 3, y: 4};
    const nodes = [{id: '__proto__', w: 10, h: 10}, {id: 'constructor', w: 20, h: 20}];
    const lay = Object.create(null);
    lay['__proto__'] = {x: 0, y: 0, w: 1, h: 1};
    lay['constructor'] = {x: 9, y: 9, w: 20, h: 20};
    const r = L.mergePositions(old, nodes, lay);
    console.log(JSON.stringify({keys: Object.keys(r), p: r['__proto__'], c: r['constructor'],
      proto: Object.getPrototypeOf(r) === null, polluted: ({}).x === undefined && ({}).w === undefined}));
    """)
    assert sorted(out["keys"]) == ["__proto__", "constructor"]
    assert out["p"] == {"x": 3, "y": 4, "w": 10, "h": 10}
    assert out["c"] == {"x": 9, "y": 9, "w": 20, "h": 20}
    assert out["proto"] and out["polluted"]
