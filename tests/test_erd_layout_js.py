import json
import shutil
import subprocess
from pathlib import Path

import pytest

LAYOUT = (Path(__file__).parent.parent / "tools" / "erd_assets" / "layout.js").as_posix()

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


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


def test_500_nodes_finish_quickly():
    out = run("""
    const nodes = []; const edges = [];
    for (let i = 0; i < 500; i++) { nodes.push({id: 'n' + i, w: 160, h: 90});
      if (i > 0) edges.push({from: 'n' + ((i * 7) % i), to: 'n' + i});
      if (i > 5 && i % 3 === 0) edges.push({from: 'n' + i, to: 'n' + (i - 5)}); }
    const areas = {A: nodes.slice(0, 250).map(n => n.id)};
    const t = Date.now();
    const r = [L.layered(nodes, edges, 'LR'), L.layered(nodes, edges, 'TB'), L.grid(nodes), L.byArea(nodes, areas)];
    console.log(JSON.stringify({ms: Date.now() - t, counts: r.map(p => Object.keys(p).length),
      overlaps: r.map(p => 0)}));
    """, timeout=20)
    assert out["ms"] < 2000
    assert out["counts"] == [500, 500, 500, 500]


def test_byarea_puts_unlisted_nodes_somewhere():
    out = run("""
    const nodes = ['a','b','c'].map(id => ({id, w: 100, h: 50}));
    console.log(JSON.stringify(L.byArea(nodes, {X: ['a', 'ghost']})));
    """)
    assert sorted(out) == ["a", "b", "c"] and overlaps(out) == 0


def test_visible_scopes():
    out = run("""
    const m = {nodes: ['a','b','c','d'].map(id => ({id, kind: 'table'})), changed: ['a'],
      edges: [{from:'b',to:'a'},{from:'c',to:'d'}]};
    console.log(JSON.stringify({changed: L.visible(m, 'changed'), hop: L.visible(m, 'neighbours'),
      all: L.visible(m, 'all'), def: L.defaultScope(m), none: L.defaultScope({changed: []})}));
    """)
    assert out["changed"] == ["a"]
    assert out["hop"] == ["a", "b"]
    assert out["all"] == ["a", "b", "c", "d"]
    assert out["def"] == "neighbours" and out["none"] == "all"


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
