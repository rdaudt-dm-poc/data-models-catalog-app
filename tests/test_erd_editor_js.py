"""The ERD editor page script (tools/erd_assets/editor.js), run under node.

Pure helpers are required directly; the flows run the whole page script on the DOM stub of
tests/erd_dom_stub.js with a mocked fetch, EventSource and clipboard, and fake timers.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.erd_edit import apply_edit
from tools.preview import working_files

ROOT = Path(__file__).parent.parent
ASSETS = (ROOT / "tools" / "erd_assets").as_posix()
EDITOR = (ROOT / "tools" / "erd_assets" / "editor.js").as_posix()
STUB = (Path(__file__).parent / "erd_dom_stub.js").as_posix()
INSTRUCTION_SAVE = "Save this session to the pull request branch, using the models workflow."
INSTRUCTION = "Open a draft pull request for my model changes in the working tree, using the models workflow."

# Same rule as test_erd_layout_js.py: locally a missing node skips, in CI it must fail.
pytestmark = pytest.mark.skipif(shutil.which("node") is None and not os.environ.get("CI"),
                                reason="node is not installed")


def node(code: str):
    done = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def pure(script: str):
    return node(f"const E = require({json.dumps(EDITOR)});\n" + script)


# ---- pure helpers ------------------------------------------------------------------------

EDIT_CASES = [
    ("table.description", {"table": "T"}, "d", {"op": "set_table", "id": "T", "fields": {"description": "d"}}),
    ("table.owner", {"table": "T"}, "o", {"op": "set_table", "id": "T", "fields": {"owner": "o"}}),
    ("table.logical_name", {"table": "T"}, "L", {"op": "set_table", "id": "T", "fields": {"logical_name": "L"}}),
    ("table.schema", {"table": "T"}, "S", {"op": "set_table", "id": "T", "fields": {"schema": "S"}}),
    ("table.name", {"table": "T"}, "N", {"op": "set_table", "id": "T", "fields": {"name": "N"}}),
    ("column.name", {"table": "T", "column": "C"}, "n", {"op": "update_column", "id": "C", "fields": {"name": "n"}}),
    ("column.type", {"table": "T", "column": "C"}, "int", {"op": "update_column", "id": "C", "fields": {"type": "int"}}),
    ("column.nullable", {"table": "T", "column": "C"}, False,
     {"op": "update_column", "id": "C", "fields": {"nullable": False}}),
    ("column.description", {"table": "T", "column": "C"}, "x",
     {"op": "update_column", "id": "C", "fields": {"description": "x"}}),
    ("column.logical_name", {"table": "T", "column": "C"}, "Nice",
     {"op": "update_column", "id": "C", "fields": {"logical_name": "Nice"}}),
    ("column.pk", {"table": "T", "column": "C"}, True, {"op": "update_column", "id": "C", "fields": {"pk": True}}),
    ("column.add", {"table": "T"}, {"name": "x", "type": "int", "nullable": True, "pk": False},
     {"op": "add_column", "table": "T", "column": {"name": "x", "type": "int", "nullable": True, "pk": False}}),
    ("column.add", {"table": "T"}, {"name": "x", "type": "int", "nullable": True, "pk": False, "description": "Why."},
     {"op": "add_column", "table": "T",
      "column": {"name": "x", "type": "int", "nullable": True, "pk": False, "description": "Why."}}),
    ("column.delete", {"table": "T", "column": "C"}, None, {"op": "delete_column", "id": "C"}),
    ("rel.to", {"table": "T", "rel": "R"}, "T2", {"op": "update_relationship", "id": "R", "fields": {"to": "T2"}}),
    ("rel.cardinality", {"table": "T", "rel": "R"}, "one-to-one",
     {"op": "update_relationship", "id": "R", "fields": {"cardinality": "one-to-one"}}),
    ("rel.identifying", {"table": "T", "rel": "R"}, True,
     {"op": "update_relationship", "id": "R", "fields": {"identifying": True}}),
    ("rel.columns", {"table": "T", "rel": "R"}, [["a", "b"], ["c", "d"]],
     {"op": "update_relationship", "id": "R", "fields": {"columns": {"a": "b", "c": "d"}}}),
    ("rel.add", {"table": "T"}, {"to": "T2", "columns": [["a", "b"]], "cardinality": "many-to-one", "identifying": False},
     {"op": "add_relationship", "table": "T", "to": "T2", "columns": {"a": "b"}, "cardinality": "many-to-one",
      "identifying": False}),
    ("rel.delete", {"table": "T", "rel": "R"}, None, {"op": "delete_relationship", "id": "R"}),
    ("table.add", {"model": "models/sqlserver/M"},
     {"schema": "HR", "name": "New", "kind": "table", "description": "d", "owner": "o",
      "column": {"name": "id", "type": "int", "nullable": False}, "pk": True, "area": "People"},
     {"op": "add_table", "model": "models/sqlserver/M", "schema": "HR", "name": "New", "kind": "table",
      "description": "d", "owner": "o", "columns": [{"name": "id", "type": "int", "nullable": False}],
      "primary": ["id"], "area": "People"}),
    ("table.add", {"model": "models/sqlserver/M"},
     {"schema": "HR", "name": "V", "kind": "view", "description": "", "owner": "o",
      "column": {"name": "id", "type": "int", "nullable": True}, "pk": False, "area": ""},
     {"op": "add_table", "model": "models/sqlserver/M", "schema": "HR", "name": "V", "kind": "view",
      "description": "", "owner": "o", "columns": [{"name": "id", "type": "int", "nullable": True}],
      "primary": []}),
    ("table.delete", {"table": "T"}, None, {"op": "delete_table", "id": "T"}),
    ("table.yaml", {"table": "T"}, "id: T\n", {"op": "set_table_yaml", "id": "T", "text": "id: T\n"}),
]


def test_edit_from_field_builds_the_exact_edit_dict_per_kind():
    cases = [[k, ids, v] for k, ids, v, _ in EDIT_CASES]
    out = pure(f"console.log(JSON.stringify({json.dumps(cases)}.map(c => E.editFromField(c[0], c[1], c[2]))));")
    for (kind, _, _, expected), got in zip(EDIT_CASES, out):
        assert got == expected, kind


def test_edit_from_field_throws_for_an_unknown_kind_and_keeps_proto_keys_as_data():
    out = pure("""
    const bad = ['column.pk2', 'table.id', '__proto__', 'constructor', 'rel.__proto__', ''].map(k => {
      try { E.editFromField(k, { table: 'T', column: 'C', rel: 'R' }, 'x'); return 'no throw'; } catch (e) { return 'threw'; }
    });
    const e = E.editFromField('rel.columns', { rel: 'R' }, [['__proto__', 'x'], ['constructor', 'y']]);
    console.log(JSON.stringify({ bad, text: JSON.stringify(e), polluted: ({}).x === undefined && Object.keys(Object.prototype).length === 0 }));
    """)
    assert out["bad"] == ["threw"] * 6
    assert json.loads(out["text"])["fields"]["columns"] == {"__proto__": "x", "constructor": "y"}
    assert out["polluted"] is True


def test_edits_built_by_the_page_are_accepted_by_the_edit_module():
    model = "models/sqlserver/AdventureWorks2019"
    shift, dept = "sqlserver.aw2019.human_resources.shift", "sqlserver.aw2019.human_resources.department"
    column = "sqlserver.aw2019.human_resources.shift.name"
    cases = [
        ["table.description", {"table": shift}, "Work shifts."],
        ["table.logical_name", {"table": shift}, "Work Shift"],
        ["column.description", {"table": shift, "column": column}, "Shift name."],
        ["column.nullable", {"table": shift, "column": column}, True],
        ["column.add", {"table": shift}, {"name": "Notes", "type": "nvarchar(50)", "nullable": True, "pk": False}],
        ["column.add", {"table": shift}, {"name": "Remark", "type": "nvarchar(50)", "nullable": True, "pk": False,
                                          "description": "A remark."}],
        ["rel.add", {"table": shift}, {"to": dept, "columns": [["ShiftID", "DepartmentID"]],
                                       "cardinality": "many-to-one", "identifying": False}],
        ["table.add", {"model": model}, {"schema": "Sales", "name": "Widget", "kind": "table", "description": "W.",
                                         "owner": "sales-team", "column": {"name": "WidgetID", "type": "int",
                                                                           "nullable": False}, "pk": True, "area": ""}],
    ]
    edits = pure(f"console.log(JSON.stringify({json.dumps(cases)}.map(c => E.editFromField(c[0], c[1], c[2]))));")
    files = working_files(Path("tests/fixtures"))
    for edit in edits:
        assert apply_edit(files, edit), edit  # raises EditError for a wrong field name


def test_merge_conflicts_keeps_pending_values_and_flags_differences():
    out = pure("""
    const a = E.mergeConflicts({ d: 'mine', same: 'x', flag: false, cols: [['a', 'b']] },
                               { d: 'theirs', same: 'x', flag: true, cols: [['a', 'b']], other: 'new' });
    const proto = E.mergeConflicts(JSON.parse('{"__proto__": "p", "constructor": "c"}'),
                                   JSON.parse('{"__proto__": "q", "constructor": "c", "x": 1}'));
    console.log(JSON.stringify({
      values: a.values, conflicts: a.conflicts.slice().sort(),
      protoValues: Object.keys(proto.values).sort().map(k => [k, proto.values[k]]),
      protoConflicts: proto.conflicts, nullProto: Object.getPrototypeOf(proto.values) === null,
      clean: Object.keys(Object.prototype).length === 0 && ({}).p === undefined }));
    """)
    assert out["values"] == {"d": "mine", "same": "x", "flag": False, "cols": [["a", "b"]], "other": "new"}
    assert out["conflicts"] == ["d", "flag"]
    assert out["protoValues"] == [["__proto__", "p"], ["constructor", "c"], ["x", 1]]
    assert out["protoConflicts"] == ["__proto__"]
    assert out["nullProto"] and out["clean"]


def test_edit_queue_coalesces_per_field_and_keeps_first_in_order():
    out = pure("""
    const q = E.createEditQueue(), seen = [];
    q.push('a', 1); q.push('b', 2); q.push('a', 3);
    seen.push(q.next());            // a:3 (coalesced, kept its first place)
    seen.push(q.next());            // null: one in flight
    q.push('a', 5);                 // 'a' is in flight: queued again, after b
    const has = q.has('a');
    q.done(); seen.push(q.next());  // b:2
    q.done(); seen.push(q.next());  // a:5
    q.done(); seen.push(q.next());  // null: empty
    q.push('__proto__', 9); q.done(); seen.push(q.next());
    console.log(JSON.stringify({ seen, has }));
    """)
    assert out["seen"] == [{"key": "a", "edit": 3}, None, {"key": "b", "edit": 2}, {"key": "a", "edit": 5}, None,
                           {"key": "__proto__", "edit": 9}]
    assert out["has"] is True


# ---- page flows --------------------------------------------------------------------------

HEADER = f"""
const {{ loadEditor, find }} = require({json.dumps(STUB)});
const ASSETS = {json.dumps(ASSETS)};
const K = 'models/sqlserver/AW';
const calls = [], handlers = {{}}, sources = [], copied = [];
const respond = (key, fn) => {{ handlers[key] = fn; }};
global.fetch = (url, opts) => {{
  opts = opts || {{}};
  const method = opts.method || 'GET';
  const call = {{ method, url, path: url.split('?')[0], body: opts.body === undefined ? undefined : JSON.parse(opts.body),
                 type: (opts.headers || {{}})['Content-Type'] }};
  calls.push(call);
  const h = handlers[method + ' ' + call.path];
  if (!h) return Promise.reject(new Error('no handler for ' + method + ' ' + url));
  // A handler returns [status, body], or a Promise of it to hold the answer back.
  return Promise.resolve(h(call)).then(([status, body]) => {{
    const text = typeof body === 'string' ? body : JSON.stringify(body);
    return {{ ok: status >= 200 && status < 300, status, json: () => new Promise(r => r(JSON.parse(text))) }};
  }});
}};
global.EventSource = function (url) {{ this.url = url; this.l = {{}}; sources.push(this); }};
EventSource.prototype.addEventListener = function (t, f) {{ (this.l[t] = this.l[t] || []).push(f); }};
EventSource.prototype.emit = function (t) {{ (this.l[t] || []).forEach(f => f({{ type: t, data: '{{}}' }})); }};
Object.defineProperty(globalThis, 'navigator', {{ configurable: true, writable: true,
  value: {{ clipboard: {{ writeText: t => {{ copied.push(t); return Promise.resolve(); }} }} }} }});
const flush = async () => {{ for (let i = 0; i < 20; i++) await new Promise(r => setImmediate(r)); }};
const edits = () => calls.filter(c => c.method === 'POST' && c.path === '/api/edit');
const count = (m, p) => calls.filter(c => c.method === m && c.path === p).length;
const byLabel = (el, l) => find(el, e => e.attrs['aria-label'] === l);
const button = (el, t) => find(el, e => e.tag === 'button' && e.textContent === t)[0];
const listItem = (el, t) => find(el, e => e.tag === 'button' && e.textContent.indexOf(t) >= 0 && /table-item/.test(e.attrs.class || ''))[0];
const MODELS = {{ models: [
  {{ key: K, platform: 'sqlserver', areas: {{ HR: ['t1'], Sales: [] }}, tables: 3 }},
  {{ key: 'models/sqlserver/Bad', platform: 'sqlserver', areas: {{}}, tables: 0, problem: 'Bad/x.yaml is not valid UTF-8' }} ] }};
const col = (id, name, extra) => Object.assign({{ id, name, type: 'int', nullable: false, pk: false, status: 'unchanged', marks: [] }}, extra || {{}});
const tnode = (id, name, cols, extra) => Object.assign({{ id, name, schema: 'HR', kind: 'table', status: 'unchanged',
  columns: cols, marks: [], impact: [] }}, extra || {{}});
const payload = (o) => {{
  o = o || {{}};
  const nodes = o.nodes || [tnode('t1', 'HR.T1', [col('t1.c1', 'c1', {{ pk: true }})], {{ status: 'changed' }}),
                           tnode('t2', 'HR.T2', [col('t2.id', 'id')])];
  return {{ diagram: {{ title: K, notes: [], limits: {{ detail_below: 100 }}, models: [{{ key: K, areas: {{ HR: ['t1'] }},
    nodes, edges: o.edges || [], changed: [], default: [],
    index: nodes.filter(n => n.kind !== 'stub').map(n => ({{ id: n.id, name: n.name, area: '' }})),
    scope: {{ description: 'tables HR.*', loaded: 2, total: 3 }} }}] }}, changed_files: o.files || [], since_files: o.since }};
}};
const tableData = (o) => Object.assign({{ id: 't1', kind: 'table', description: 'd', owner: 'o',
  logical: {{ name: 'T one' }}, physical: {{ service: 's', database: 'db', schema: 'HR', name: 'T1' }},
  attributes: [{{ id: 't1.c1', description: '', physical: {{ name: 'c1', type: 'int', nullable: false }}, classification: 'internal' }}],
  keys: {{ primary: ['c1'] }}, relationships: [] }}, o || {{}});
const tableReply = (data) => [200, {{ table: {{ id: data.id, path: K + '/HR.T1.yaml', kind: 'table', text: 'id: ' + data.id + '\\n', data }} }}];
let setCalls = [];
const boot = async () => {{
  const env = loadEditor(ASSETS);
  const orig = window.ErdViewer.setDiagram;
  window.ErdViewer.setDiagram = (d, opts) => {{ setCalls.push({{ d, opts }}); return orig(d, opts); }};
  await flush();
  return env;
}};
const scoped = () => {{
  respond('GET /api/diagram', () => [200, payload()]);
  respond('GET /api/layout', () => [200, {{ layout: {{}} }}]);
  respond('PUT /api/layout', () => [200, {{ ok: true }}]);
  respond('GET /api/models', () => [200, MODELS]);
  respond('GET /api/table', c => c.url.indexOf('t2') >= 0 ? tableReply(tableData({{ id: 't2', attributes: [
    {{ id: 't2.id', physical: {{ name: 'id', type: 'int', nullable: false }} }}] }})) : tableReply(tableData()));
}};
"""


def run(script: str):
    code = HEADER + "(async () => {\n" + script + "\n})().catch(e => { console.error(e && e.stack || e); process.exit(1); });"
    return node(code)


def test_start_screen_lists_models_posts_the_scope_and_confirms_a_large_load():
    out = run("""
    respond('GET /api/diagram', () => [200, { diagram: null, needs_scope: true }]);
    respond('GET /api/models', () => [200, MODELS]);
    respond('GET /api/layout', () => [200, { layout: {} }]);
    const replies = [[422, { error: '200 tables would load, above 150; choose a subject area', kind: 'needs_confirmation' }],
                     [200, payload()]];
    respond('POST /api/scope', () => replies.shift());
    const { panel, editor } = await boot();
    const listed = panel.textContent;
    const hint = find(editor, e => /erd-hint/.test(e.attrs.class || ''))[0];
    const hintShown = !!hint && !hint.hidden;
    const model = byLabel(panel, 'Model')[0];
    model.value = K; model.fire('change');
    const radio = find(panel, e => e.tag === 'input' && e.attrs.type === 'radio' && e.value === 'tables')[0];
    radio.checked = true; radio.fire('change');
    byLabel(panel, 'Table name patterns')[0].value = 'HumanResources.Employee*\\n\\n  Person.* \\n';
    const depth = byLabel(panel, 'Depth')[0].value;
    button(panel, 'Load').fire('click');
    await flush();
    const first = calls.filter(c => c.path === '/api/scope')[0];
    const message = panel.textContent;
    const anyway = button(panel, 'Load anyway');
    const before = setCalls.length;
    anyway.fire('click');
    await flush();
    const second = calls.filter(c => c.path === '/api/scope')[1];
    console.log(JSON.stringify({ listed, hintShown, depth, first: first.body, type: first.type, message, before,
      second: second.body, set: setCalls.length, keep: setCalls[0] && setCalls[0].opts,
      hintAfter: hint.hidden, after: panel.textContent, layout: count('GET', '/api/layout') }));
    """)
    assert "models/sqlserver/AW" in out["listed"] and "Bad/x.yaml is not valid UTF-8" in out["listed"]
    assert "all 3 tables, at your own risk" in out["listed"]
    assert out["hintShown"] and out["depth"] == "1"
    assert out["first"] == {"model": "models/sqlserver/AW", "tables": ["HumanResources.Employee*", "Person.*"],
                            "areas": [], "whole_model": False, "depth": 1, "allow_large": False}
    assert out["type"] == "application/json"
    assert "200 tables would load" in out["message"] and out["before"] == 0
    assert out["second"] == {**out["first"], "allow_large": True}
    assert out["set"] == 1 and out["keep"] == {"keepView": True}
    assert out["hintAfter"] is True
    assert "tables HR.*" in out["after"] and "2/3" in out["after"]
    assert out["layout"] == 1


def test_start_screen_area_and_whole_model_bodies_and_an_empty_scope_shows_only_the_message():
    out = run("""
    respond('GET /api/diagram', () => [200, { diagram: null, needs_scope: true }]);
    respond('GET /api/models', () => [200, MODELS]);
    respond('POST /api/scope', () => [422, { error: 'nothing matched HR.Nope', kind: 'empty' }]);
    const { panel } = await boot();
    const pick = v => { const r = find(panel, e => e.tag === 'input' && e.attrs.type === 'radio' && e.value === v)[0];
                        r.checked = true; r.fire('change'); };
    pick('area');
    const area = byLabel(panel, 'Subject area')[0];
    const areas = area.options.map(o => o.value);
    area.value = 'HR'; area.fire('change');
    const depth = byLabel(panel, 'Depth')[0]; depth.value = '0'; depth.fire('change');
    button(panel, 'Load').fire('click'); await flush();
    pick('whole');
    button(panel, 'Load').fire('click'); await flush();
    const bodies = calls.filter(c => c.path === '/api/scope').map(c => c.body);
    console.log(JSON.stringify({ areas, bodies, text: panel.textContent, anyway: !!button(panel, 'Load anyway'),
      set: setCalls.length, diagrams: count('GET', '/api/diagram') }));
    """)
    assert out["areas"] == ["HR", "Sales"]
    assert out["bodies"][0] == {"model": "models/sqlserver/AW", "tables": [], "areas": ["HR"], "whole_model": False,
                                "depth": 0, "allow_large": False}
    assert out["bodies"][1] == {"model": "models/sqlserver/AW", "tables": [], "areas": [], "whole_model": True,
                                "depth": 0, "allow_large": False}
    assert "nothing matched HR.Nope" in out["text"] and not out["anyway"]
    assert out["set"] == 0 and out["diagrams"] == 1


def test_typing_posts_one_debounced_update_and_shows_a_rejection_beside_the_field():
    out = run("""
    scoped();
    const replies = [[422, { error: 'the edit would break the model: c2 is bad' }], [200, payload()]];
    respond('POST /api/edit', () => replies.shift());
    const { panel, clock } = await boot();
    const shown = setCalls.length;
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const name = byLabel(panel, 'Column name')[0];
    name.focus(); name.value = 'c'; name.fire('input'); clock.advance(200);
    name.value = 'c2'; name.fire('input'); clock.advance(399);
    const early = edits().length;
    clock.advance(1);
    const sent = edits().map(c => c.body);
    await flush();
    const rejected = { same: byLabel(panel, 'Column name')[0] === name, value: name.value,
                       invalid: name.attrs['aria-invalid'], text: panel.textContent, focused: document.activeElement === name };
    respond('GET /api/table', () => tableReply(tableData({ attributes: [{ id: 't1.c1', description: '',
      physical: { name: 'c3', type: 'int', nullable: false }, classification: 'internal' }], keys: { primary: ['c3'] } })));
    name.value = 'c3'; name.fire('input'); clock.advance(400);
    await flush();
    console.log(JSON.stringify({ shown, early, sent, rejected, second: edits()[1].body,
      set: setCalls.length - shown, keep: setCalls[setCalls.length - 1].opts,
      invalid: name.attrs['aria-invalid'] || null, text: panel.textContent, same: byLabel(panel, 'Column name')[0] === name,
      value: name.value }));
    """)
    assert out["shown"] == 1 and out["early"] == 0
    assert out["sent"] == [{"op": "update_column", "id": "t1.c1", "fields": {"name": "c2"}}]
    r = out["rejected"]
    assert r["same"] and r["value"] == "c2" and r["invalid"] == "true" and r["focused"]
    assert "c2 is bad" in r["text"] and "invalid" in r["text"]
    assert out["second"] == {"op": "update_column", "id": "t1.c1", "fields": {"name": "c3"}}
    assert out["set"] >= 1 and out["keep"] == {"keepView": True}
    assert out["invalid"] in (None, "false") and "c2 is bad" not in out["text"]
    assert out["same"] and out["value"] == "c3"


def test_checkboxes_post_at_once_edits_run_one_at_a_time_and_a_500_shows_in_the_banner():
    out = run("""
    scoped();
    const held = [];
    respond('POST /api/edit', c => [500, { error: 'the file could not be written; is it open in another program?' }]);
    const { panel, clock } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const nullable = byLabel(panel, 'Nullable')[0];
    nullable.checked = true; nullable.fire('change');
    const pk = byLabel(panel, 'Primary key')[0];
    pk.checked = false; pk.fire('change');
    const immediate = edits().map(c => c.body);
    await flush();
    console.log(JSON.stringify({ immediate, all: edits().map(c => c.body), text: panel.textContent }));
    """)
    assert out["immediate"] == [{"op": "update_column", "id": "t1.c1", "fields": {"nullable": True}}]
    assert out["all"][1] == {"op": "update_column", "id": "t1.c1", "fields": {"pk": False}}
    assert "is it open in another program?" in out["text"]


def test_delete_column_needs_two_clicks_and_add_column_posts_add_column():
    out = run("""
    scoped();
    respond('POST /api/edit', () => [200, payload()]);
    const { panel } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const del = byLabel(panel, 'Delete column')[0];
    del.fire('click');
    const afterOne = edits().length, text = panel.textContent;
    const sure = button(panel, 'Yes, delete');
    sure.fire('click'); await flush();
    byLabel(panel, 'New column name')[0].value = 'Notes';
    byLabel(panel, 'New column type')[0].value = 'nvarchar(50)';
    const n = byLabel(panel, 'New column nullable')[0]; n.checked = true;
    button(panel, 'Add column').fire('click'); await flush();
    console.log(JSON.stringify({ afterOne, text, all: edits().map(c => c.body) }));
    """)
    assert out["afterOne"] == 0 and "Yes, delete" in out["text"]
    assert out["all"] == [{"op": "delete_column", "id": "t1.c1"},
                          {"op": "add_column", "table": "t1",
                           "column": {"name": "Notes", "type": "nvarchar(50)", "nullable": True, "pk": False}}]


def test_add_column_form_sends_the_description():
    out = run("""
    scoped();
    respond('POST /api/edit', () => [200, payload()]);
    const { panel } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    byLabel(panel, 'New column name')[0].value = 'Notes';
    byLabel(panel, 'New column type')[0].value = 'nvarchar(50)';
    byLabel(panel, 'New column description')[0].value = 'Free text.';
    button(panel, 'Add column').fire('click'); await flush();
    console.log(JSON.stringify({ body: edits()[0].body, cleared: byLabel(panel, 'New column description')[0].value }));
    """)
    assert out["body"]["column"]["description"] == "Free text." and out["cleared"] == ""


def test_relationship_form_lists_targets_fetches_target_columns_and_posts():
    out = run("""
    scoped();
    respond('POST /api/edit', () => [200, payload()]);
    const { panel } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    button(panel, 'Add relationship').fire('click'); await flush();
    const to = byLabel(panel, 'New relationship target')[0];
    const targets = to.options.map(o => [o.value, o.textContent]);
    to.value = 't2'; to.fire('change'); await flush();
    const tcol = byLabel(panel, 'New relationship target column')[0];
    const tcols = tcol.options.map(o => o.value);
    tcol.value = 'id';
    byLabel(panel, 'New relationship source column')[0].value = 'c1';
    button(panel, 'Save relationship').fire('click'); await flush();
    console.log(JSON.stringify({ targets, tcols, fetched: calls.filter(c => c.path === '/api/table').map(c => c.url),
      all: edits().map(c => c.body) }));
    """)
    assert ["t2", "HR.T2"] in out["targets"]
    assert "id" in out["tcols"]
    assert "/api/table?id=t2" in out["fetched"]
    assert out["all"] == [{"op": "add_relationship", "table": "t1", "to": "t2", "columns": {"c1": "id"},
                           "cardinality": "many-to-one", "identifying": False}]


def test_a_change_event_refetches_and_merges_keeping_a_pending_field_as_a_conflict():
    out = run("""
    scoped();
    const { panel, clock } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const desc = byLabel(panel, 'Table description')[0], owner = byLabel(panel, 'Owner')[0];
    desc.focus(); desc.value = 'mine'; desc.fire('input');
    respond('GET /api/table', () => tableReply(tableData({ description: 'theirs', owner: 'new owner' })));
    const diagramsBefore = count('GET', '/api/diagram'), setBefore = setCalls.length;
    sources[0].emit('changed'); await flush();
    const merged = { desc: desc.value, owner: owner.value, same: byLabel(panel, 'Table description')[0] === desc,
                     text: panel.textContent, diagrams: count('GET', '/api/diagram') - diagramsBefore,
                     set: setCalls.length - setBefore, keep: setCalls[setCalls.length - 1].opts };
    sources[0].emit('error');
    const lost = panel.textContent;
    sources[0].emit('open'); await flush();
    const back = { text: panel.textContent, diagrams: count('GET', '/api/diagram') - diagramsBefore };
    respond('GET /api/table', () => [404, { error: 'no such table' }]);
    sources[0].emit('changed'); await flush();
    clock.advance(1000); await flush();
    console.log(JSON.stringify({ merged, lost, back, gone: panel.textContent,
      inputs: byLabel(panel, 'Table description').length, posted: edits().length, url: sources[0].url }));
    """)
    m = out["merged"]
    assert out["url"] == "/api/events"
    assert m["desc"] == "mine" and m["owner"] == "new owner" and m["same"]
    assert "conflict" in m["text"]
    assert m["diagrams"] == 1 and m["set"] == 1 and m["keep"] == {"keepView": True}
    assert "connection lost, retrying" in out["lost"]
    assert "connection lost" not in out["back"]["text"] and out["back"]["diagrams"] == 2
    assert "this table was removed" in out["gone"] and out["inputs"] == 0 and out["posted"] == 0


def test_saved_layout_is_restored_and_moves_are_saved():
    out = run("""
    scoped();
    respond('GET /api/layout', () => [200, { layout: { [K]: { t1: [5, 6] }, other: { x: [1, 1] } } }]);
    const puts = [];
    respond('PUT /api/layout', c => { puts.push(c.body); return [200, { ok: true }]; });
    const { root, clock } = await boot();
    const restored = window.ErdViewer.getPositions();
    const svg = find(root, e => e.tag === 'svg')[0];
    const g = find(root, e => e.attrs.class === 'nodes')[0].children[1];
    g.fire('pointerdown', { clientX: 100, clientY: 100, pointerId: 1 });
    svg.fire('pointermove', { clientX: 160, clientY: 100 }); svg.fire('pointerup', {});
    clock.advance(500); await flush();
    console.log(JSON.stringify({ restored, puts, diagrams: count('GET', '/api/diagram') }));
    """)
    assert out["restored"] == {"t1": [5, 6]}
    assert len(out["puts"]) == 1 and out["puts"][0]["model"] == "models/sqlserver/AW"
    assert sorted(out["puts"][0]["positions"]) == ["t1", "t2"]
    assert out["diagrams"] == 1  # a move never refetches


HOSTILE = "</script><img src=x onerror=alert(1)>"


def test_hostile_names_reach_the_page_as_text_only():
    hostile_node = json.dumps({"nodes": [
        {"id": "__proto__", "name": HOSTILE, "schema": "x", "kind": "table", "status": "added", "marks": [],
         "impact": [], "columns": [{"id": "__proto__.c", "name": "__proto__", "type": "int", "status": "added"}]},
        {"id": "constructor", "name": "constructor", "kind": "stub", "status": "unchanged", "columns": [],
         "marks": [], "impact": []}]})
    table = json.dumps({"table": {"id": "__proto__", "path": "p", "kind": "table", "text": HOSTILE, "data": {
        "id": "__proto__", "description": HOSTILE, "owner": "\"'><b>", "physical": {"schema": "x", "name": HOSTILE},
        "attributes": [{"id": "__proto__.c", "physical": {"name": "__proto__", "type": HOSTILE}},
                       {"id": "constructor", "physical": {"name": "constructor", "type": "int"}}],
        "keys": {"primary": ["__proto__"]},
        "relationships": [{"id": "__proto__", "to": "constructor", "columns": {"__proto__": "constructor"},
                           "cardinality": HOSTILE}]}}})
    out = run(f"""
    scoped();
    const H = JSON.parse({json.dumps(hostile_node)});
    respond('GET /api/diagram', () => [200, payload({{ nodes: H.nodes }})]);
    respond('GET /api/table', () => [200, {json.dumps(table)}]);
    const {{ panel, created }} = await boot();
    listItem(panel, '</script>').fire('click'); await flush();
    button(panel, 'Show YAML').fire('click');
    const values = find(panel, e => typeof e.value === 'string').map(e => e.value);
    const tags = Array.from(new Set(created.map(e => e.tag))).sort();
    const attrNames = Array.from(new Set([].concat(...created.map(e => Object.keys(e.attrs))))).sort();
    const classes = created.map(e => e.attrs.class).filter(Boolean);
    const attrValues = [].concat(...created.map(e => Object.values(e.attrs)));
    console.log(JSON.stringify({{ text: panel.textContent, values, tags, attrNames, classes, attrValues,
      clean: Object.keys(Object.prototype).length === 0 && Object.getPrototypeOf({{}}) === Object.prototype }}));
    """)
    assert HOSTILE in out["text"]
    assert "__proto__" in out["values"] and HOSTILE in out["values"]
    assert set(out["tags"]) <= {"div", "span", "button", "input", "select", "option", "label", "textarea", "ul",
                                "li", "details", "summary", "h2", "h3", "p", "form", "fieldset", "legend"}
    assert set(out["attrNames"]) <= {"class", "type", "aria-label", "aria-invalid", "aria-live", "role", "rows",
                                     "name", "placeholder", "readonly", "spellcheck", "aria-expanded",
                                     "aria-required"}
    assert all(re.fullmatch(r"[a-z0-9 -]+", c) for c in out["classes"]), out["classes"]
    assert not any("<" in v or "__proto__" in v or "constructor" in v for v in out["attrValues"])
    assert out["clean"]


def test_hand_off_panel_lists_changed_files_and_copies_the_instruction():
    out = run("""
    scoped();
    respond('GET /api/diagram', () => [200, payload({ files: ['models/sqlserver/AW/HR.T1.yaml'] })]);
    const { panel } = await boot();
    button(panel, 'Propose this change').fire('click');
    const box = find(panel, e => e.tag === 'textarea' && e.readOnly === true)[0];
    button(panel, 'Copy').fire('click'); await flush();
    console.log(JSON.stringify({ text: panel.textContent, value: box.value, copied }));
    """)
    assert "models/sqlserver/AW/HR.T1.yaml" in out["text"]
    assert out["value"] == INSTRUCTION and out["copied"] == [INSTRUCTION]
    assert "will open the draft pull request" in out["text"]


def test_the_save_box_shows_the_since_files_and_copies_its_instruction():
    out = run("""
    scoped();
    respond('GET /api/diagram', () => [200, payload({ files: ['models/a/A/ALL.yaml'], since: ['models/a/A/SINCE.yaml'] })]);
    const { panel } = await boot();
    button(panel, 'Save session').fire('click');
    const boxes = find(panel, e => e.tag === 'textarea' && e.readOnly === true);
    const copies = find(panel, e => e.tag === 'button' && e.textContent === 'Copy');
    copies[copies.length - 1].fire('click'); await flush();
    console.log(JSON.stringify({ text: panel.textContent, values: boxes.map(b => b.value), copied }));
    """)
    assert "Save this session" in out["text"] and "models/a/A/SINCE.yaml" in out["text"]
    assert "models/a/A/ALL.yaml" not in out["text"]
    assert out["copied"] == [INSTRUCTION_SAVE]
    assert INSTRUCTION_SAVE in out["values"]


def test_the_save_box_falls_back_to_changed_files_and_the_original_box_still_copies():
    out = run("""
    scoped();
    respond('GET /api/diagram', () => [200, payload({ files: ['models/a/A/ALL.yaml'], since: [] })]);
    const { panel } = await boot();
    button(panel, 'Save session').fire('click');
    const text = panel.textContent;
    button(panel, 'Propose this change').fire('click');
    const boxes = find(panel, e => e.tag === 'textarea' && e.readOnly === true);
    const copies = find(panel, e => e.tag === 'button' && e.textContent === 'Copy');
    copies[0].fire('click'); await flush();
    console.log(JSON.stringify({ text, values: boxes.map(b => b.value), copied }));
    """)
    assert "models/a/A/ALL.yaml" in out["text"]
    assert out["copied"] == [INSTRUCTION] and INSTRUCTION in out["values"]


def test_hand_off_without_changes_says_so():
    out = run("""
    scoped();
    const { panel } = await boot();
    button(panel, 'Propose this change').fire('click');
    console.log(JSON.stringify({ text: panel.textContent }));
    """)
    assert "no changes yet" in out["text"]


def test_editor_script_has_no_blocking_dialogs_and_no_html_injection():
    source = (ROOT / "tools" / "erd_assets" / "editor.js").read_text(encoding="utf-8")
    assert not re.search(r"\b(alert|confirm|prompt)\s*\(", source)
    assert not re.search(r"innerHTML|outerHTML|insertAdjacent|document\.write|\beval\s*\(|new Function", source)


# ---- review round 1 ----------------------------------------------------------------------

def test_saved_places_of_tables_outside_the_scope_survive_a_move_and_return_with_them():
    out = run("""
    scoped();
    respond('GET /api/layout', () => [200, { layout: { [K]: { t1: [5, 6], z: [9, 9] } } }]);
    const puts = [];
    respond('PUT /api/layout', c => { puts.push(c.body.positions); return [200, { ok: true }]; });
    const { root, clock } = await boot();
    const svg = find(root, e => e.tag === 'svg')[0];
    const g = find(root, e => e.attrs.class === 'nodes')[0].children[1];
    g.fire('pointerdown', { clientX: 100, clientY: 100, pointerId: 1 });
    svg.fire('pointermove', { clientX: 160, clientY: 100 }); svg.fire('pointerup', {});
    clock.advance(500); await flush();
    const afterDrag = puts[puts.length - 1];
    // z comes into the scope later: it gets its saved place
    const p = payload({ nodes: [tnode('t1', 'HR.T1', [col('t1.c1', 'c1')]), tnode('t2', 'HR.T2', [col('t2.id', 'id')]),
                                tnode('z', 'HR.Z', [col('z.id', 'id')])] });
    respond('GET /api/diagram', () => [200, p]);
    sources[0].emit('changed'); await flush();
    const zBack = window.ErdViewer.getPositions().z;
    // z leaves again; a layout reset in the viewer drops the places of the loaded tables only
    respond('GET /api/diagram', () => [200, payload()]);
    sources[0].emit('changed'); await flush();
    clock.advance(600); await flush();
    const layoutSel = find(root, e => e.tag === 'select')[1];
    layoutSel.value = 'grid'; layoutSel.fire('change'); clock.advance(600); await flush();
    console.log(JSON.stringify({ afterDrag, zBack, reset: puts[puts.length - 1] }));
    """)
    assert out["afterDrag"]["z"] == [9, 9] and out["afterDrag"]["t1"] == [5, 6] and "t2" in out["afterDrag"]
    assert out["zBack"] == [9, 9]
    assert out["reset"] == {"z": [9, 9]}


def test_switching_tables_with_a_refused_value_asks_inline_first():
    out = run("""
    scoped();
    respond('POST /api/edit', () => [422, { error: 'c2 is bad' }]);
    const { panel, clock } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const name = byLabel(panel, 'Column name')[0];
    name.value = 'c2'; name.fire('input'); clock.advance(400); await flush();
    const before = calls.filter(c => c.url.indexOf('t2') >= 0).length;
    listItem(panel, 'HR.T2').fire('click'); await flush();
    const asked = { text: panel.textContent, fetched: calls.filter(c => c.url.indexOf('t2') >= 0).length - before };
    button(panel, 'Stay').fire('click'); await flush();
    const stayed = { text: panel.textContent, same: byLabel(panel, 'Column name')[0] === name, value: name.value };
    listItem(panel, 'HR.T2').fire('click'); await flush();
    button(panel, 'Discard').fire('click'); await flush();
    console.log(JSON.stringify({ asked, stayed, after: byLabel(panel, 'Column name').map(i => i.value),
      text: panel.textContent }));
    """)
    assert "1 unsaved change" in out["asked"]["text"] and "= c2" in out["asked"]["text"]
    assert out["asked"]["fetched"] == 0
    assert "unsaved change" not in out["stayed"]["text"] and out["stayed"]["same"] and out["stayed"]["value"] == "c2"
    assert out["after"] == ["id"] and "unsaved change" not in out["text"]


def test_a_refusal_for_a_closed_form_or_removed_row_shows_in_the_banner():
    out = run("""
    scoped();
    respond('POST /api/edit', () => [422, { error: 'owner is bad' }]);
    const { panel, clock } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const owner = byLabel(panel, 'Owner')[0];
    owner.value = 'x'; owner.fire('input');       // still debouncing
    listItem(panel, 'HR.T2').fire('click');       // flushes it, then switches
    const sent = edits().map(c => c.body);
    await flush();
    const switched = { text: panel.textContent, cols: byLabel(panel, 'Column name').map(i => i.value) };
    // a column removed on disk while its new name is still being typed
    respond('GET /api/table', () => tableReply(tableData({ id: 't2', attributes: [] })));
    const name = byLabel(panel, 'Column name')[0];
    name.value = 'renamed'; name.fire('input');
    sources[0].emit('changed'); await flush();
    clock.advance(1000); await flush();
    console.log(JSON.stringify({ sent, switched, text: panel.textContent, posts: edits().length }));
    """)
    assert out["sent"] == [{"op": "set_table", "id": "t1", "fields": {"owner": "x"}}]
    assert "Not saved (table t1, owner): owner is bad" in out["switched"]["text"]
    assert out["switched"]["cols"] == ["id"]
    assert "Not saved (table t2, column t2.id, name): it was removed on disk; your value was renamed" in out["text"]
    assert out["posts"] == 1


def test_typing_right_after_an_accepted_edit_is_no_conflict_but_an_outside_change_is():
    out = run("""
    scoped();
    respond('POST /api/edit', () => [200, payload()]);
    const { panel, clock } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const owner = byLabel(panel, 'Owner')[0], desc = byLabel(panel, 'Table description')[0];
    respond('GET /api/table', () => tableReply(tableData({ owner: 'o2' })));
    owner.value = 'o2'; owner.fire('input'); clock.advance(400);
    desc.value = 'mine'; desc.fire('input');        // B typed within 400 ms of A's edit
    await flush();                                   // A accepted, table refetched and merged
    const quiet = { text: panel.textContent, invalid: desc.attrs['aria-invalid'] || null, desc: desc.value };
    respond('GET /api/table', () => tableReply(tableData({ owner: 'o2', description: 'theirs' })));
    sources[0].emit('changed'); await flush();
    console.log(JSON.stringify({ quiet, text: panel.textContent, desc: desc.value, invalid: desc.attrs['aria-invalid'] }));
    """)
    assert "conflict" not in out["quiet"]["text"] and out["quiet"]["invalid"] is None
    assert out["quiet"]["desc"] == "mine"
    assert "conflict" in out["text"] and out["desc"] == "mine" and out["invalid"] == "true"


def test_minor_fixes_closed_stream_stale_diagram_noop_pair_and_yaml_messages():
    out = run("""
    scoped();
    const rel = { id: 'r1', to: 't2', columns: { c1: 'id' }, cardinality: 'many-to-one', identifying: false };
    respond('GET /api/table', c => c.url.indexOf('t2') >= 0
      ? tableReply(tableData({ id: 't2', attributes: [{ id: 't2.id', physical: { name: 'id', type: 'int' } }] }))
      : tableReply(tableData({ relationships: [rel] })));
    const { panel } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    // choosing only the source of a new column pair writes nothing
    button(panel, 'Add column pair').fire('click');
    const src = byLabel(panel, 'Source column');
    src[src.length - 1].value = 'c1'; src[src.length - 1].fire('change'); await flush();
    const noop = edits().length;
    // a slow diagram GET started before an edit must not replace the edit's newer diagram
    let release;
    respond('GET /api/diagram', () => new Promise(r => { release = () => r([200, payload()]); }));
    sources[0].emit('changed');
    const three = payload({ nodes: [tnode('t1', 'HR.T1', [col('t1.c1', 'c1')]), tnode('t2', 'HR.T2', [col('t2.id', 'id')]),
                                    tnode('t3', 'HR.T3', [col('t3.id', 'id')])] });
    respond('POST /api/edit', () => [200, three]);
    const card = byLabel(panel, 'Cardinality')[0]; card.value = 'one-to-one'; card.fire('change'); await flush();
    const setBefore = setCalls.length;
    release(); await flush();
    const stale = { set: setCalls.length - setBefore, t3: !!listItem(panel, 'HR.T3') };
    // YAML: refused, then changed on disk too: both messages
    respond('POST /api/edit', () => [422, { error: 'the YAML does not parse' }]);
    button(panel, 'Show YAML').fire('click');
    const box = byLabel(panel, 'Table YAML')[0];
    box.value = 'id: t1\\n: :'; box.fire('input'); box.fire('blur'); await flush();
    respond('GET /api/table', () => [200, { table: { id: 't1', path: K + '/HR.T1.yaml', kind: 'table',
      text: 'id: t1\\n# edited\\n', data: tableData({ relationships: [rel] }) } }]);
    respond('GET /api/diagram', () => [200, three]);
    sources[0].emit('changed'); await flush();
    const yaml = panel.textContent;
    // the stream closed for good
    sources[0].readyState = 2; sources[0].emit('error');
    console.log(JSON.stringify({ noop, stale, yaml, closed: panel.textContent }));
    """)
    assert out["noop"] == 0
    assert out["stale"] == {"set": 0, "t3": True}
    assert "invalid: This text is not valid YAML." in out["yaml"] and "conflict: changed on disk" in out["yaml"]
    assert "the YAML does not parse" in out["yaml"]  # the server's text, in the details
    assert "connection closed, reload the page" in out["closed"]


def test_a_table_whose_id_changed_in_its_yaml_is_reopened_under_the_new_id():
    out = run("""
    scoped();
    const { panel } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const renamed = payload({ nodes: [tnode('t1b', 'HR.T1', [col('t1b.c1', 'c1')]), tnode('t2', 'HR.T2', [col('t2.id', 'id')])] });
    respond('GET /api/diagram', () => [200, renamed]);
    respond('GET /api/table', c => c.url.indexOf('t1b') >= 0 ? tableReply(tableData({ id: 't1b' }))
      : c.url.indexOf('t2') >= 0 ? tableReply(tableData({ id: 't2' })) : [404, { error: 'no such table' }]);
    sources[0].emit('changed'); await flush();
    console.log(JSON.stringify({ text: panel.textContent, desc: byLabel(panel, 'Table description').length,
      fetched: calls.filter(c => c.url === '/api/table?id=t1b').length }));
    """)
    assert "this table was removed" not in out["text"]
    assert out["desc"] == 1 and out["fetched"] >= 2


# ---- review round 2 ----------------------------------------------------------------------

def test_a_drag_still_in_the_move_debounce_survives_a_new_node_set():
    out = run("""
    scoped();
    respond('GET /api/layout', () => [200, { layout: { [K]: { t2: [1, 1] } } }]);
    const puts = [];
    respond('PUT /api/layout', c => { puts.push(c.body.positions); return [200, { ok: true }]; });
    const { root, clock } = await boot();
    const svg = find(root, e => e.tag === 'svg')[0];
    const g = find(root, e => e.attrs.class === 'nodes')[0].children[1];   // t2, restored at [1, 1]
    g.fire('pointerdown', { clientX: 100, clientY: 100, pointerId: 1 });
    svg.fire('pointermove', { clientX: 104, clientY: 104 }); svg.fire('pointerup', {});
    const dragged = window.ErdViewer.getPositions().t2;                  // the move is not reported yet
    respond('GET /api/diagram', () => [200, payload({ nodes: [tnode('t1', 'HR.T1', [col('t1.c1', 'c1')]),
      tnode('t2', 'HR.T2', [col('t2.id', 'id')]), tnode('t3', 'HR.T3', [col('t3.id', 'id')])] })]);
    sources[0].emit('changed'); await flush();
    const after = window.ErdViewer.getPositions().t2;
    clock.advance(600); await flush();
    console.log(JSON.stringify({ dragged, after, put: puts[puts.length - 1] }));
    """)
    assert out["dragged"] == [5, 5]
    assert out["after"] == [5, 5] and out["put"]["t2"] == [5, 5]


def test_a_failed_layout_read_saves_nothing_and_is_retried():
    out = run("""
    scoped();
    const gets = [[500, { error: 'boom' }], [200, { layout: { [K]: { z: [9, 9] } } }]];
    respond('GET /api/layout', () => gets.shift());
    const puts = [];
    respond('PUT /api/layout', c => { puts.push(c.body.positions); return [200, { ok: true }]; });
    const { root, clock } = await boot();
    const drag = () => {
      const svg = find(root, e => e.tag === 'svg')[0];
      const g = find(root, e => e.attrs.class === 'nodes')[0].children[0];
      g.fire('pointerdown', { clientX: 100, clientY: 100, pointerId: 1 });
      svg.fire('pointermove', { clientX: 150, clientY: 100 }); svg.fire('pointerup', {});
      clock.advance(600);
    };
    drag(); await flush();
    const early = puts.length;
    sources[0].emit('changed'); await flush();     // the next payload asks for the layout again
    drag(); await flush();
    console.log(JSON.stringify({ early, layoutGets: count('GET', '/api/layout'), put: puts[puts.length - 1] }));
    """)
    assert out["early"] == 0 and out["layoutGets"] == 2
    assert out["put"]["z"] == [9, 9] and "t1" in out["put"]


def test_scope_load_failures_show_a_message_and_re_enable_load():
    out = run("""
    respond('GET /api/diagram', () => [200, { diagram: null, needs_scope: true }]);
    respond('GET /api/models', () => [200, MODELS]);
    const replies = [() => Promise.reject(new Error('network down')), () => [500, 'not json <html>']];
    respond('POST /api/scope', () => replies.shift()());
    const { panel } = await boot();
    byLabel(panel, 'Table name patterns')[0].value = 'HR.*';
    const load = button(panel, 'Load');
    load.fire('click');
    const during = load.disabled;
    await flush();
    const first = { text: panel.textContent, disabled: load.disabled };
    load.fire('click'); await flush();
    console.log(JSON.stringify({ during, first, text: panel.textContent, disabled: load.disabled, set: setCalls.length }));
    """)
    assert out["during"] is True
    assert "the editor server is not reachable" in out["first"]["text"] and out["first"]["disabled"] is False
    assert "the scope could not be loaded (500)" in out["text"] and out["disabled"] is False
    assert out["set"] == 0


def test_the_show_filter_keeps_the_saved_layout_and_every_load_starts_with_all_tables():
    out = run("""
    scoped();
    const changedPayload = () => { const p = payload(); p.diagram.models[0].changed = ['t1'];
                                   p.diagram.models[0].default = ['t1']; return p; };
    respond('GET /api/diagram', () => [200, changedPayload()]);
    respond('GET /api/layout', () => [200, { layout: { [K]: { t1: [5, 6], t2: [7, 8], z: [9, 9] } } }]);
    const puts = [];
    respond('PUT /api/layout', c => { puts.push(c.body.positions); return [200, { ok: true }]; });
    const { root, clock } = await boot();
    const show = find(root, e => e.tag === 'select')[0];
    const first = show.value;
    show.value = 'changed'; show.fire('change'); clock.advance(600); await flush();
    const hidden = { drawn: find(root, e => e.attrs.class === 'nodes')[0].children.length, pos: window.ErdViewer.getPositions() };
    show.value = 'all'; show.fire('change'); clock.advance(600); await flush();
    const back = find(root, e => e.attrs.class === 'nodes')[0].children.map(g => g.attrs.transform);
    console.log(JSON.stringify({ first, hidden, back, puts }));
    """)
    assert out["first"] == "all"  # not "With neighbours", although the model has changes
    assert out["hidden"]["drawn"] == 1 and out["hidden"]["pos"] == {"t1": [5, 6], "t2": [7, 8]}
    assert out["back"] == ["translate(5 6)", "translate(7 8)"]
    assert out["puts"] == []


def test_change_scope_opens_with_the_current_scope_filled_in():
    out = run("""
    respond('GET /api/diagram', () => [200, { diagram: null, needs_scope: true }]);
    respond('GET /api/models', () => [200, MODELS]);
    respond('GET /api/layout', () => [200, { layout: {} }]);
    respond('POST /api/scope', () => [200, payload()]);
    const { panel } = await boot();
    byLabel(panel, 'Table name patterns')[0].value = 'HR.T*\\nPerson.*';
    const depth = byLabel(panel, 'Depth')[0]; depth.value = '2'; depth.fire('change');
    button(panel, 'Load').fire('click'); await flush();
    button(panel, 'Change scope').fire('click'); await flush();
    const tablesView = { text: byLabel(panel, 'Table name patterns')[0].value, depth: byLabel(panel, 'Depth')[0].value,
      model: byLabel(panel, 'Model')[0].value };
    const r = find(panel, e => e.tag === 'input' && e.attrs.type === 'radio' && e.value === 'area')[0];
    r.checked = true; r.fire('change');
    const area = byLabel(panel, 'Subject area')[0]; area.value = 'Sales'; area.fire('change');
    button(panel, 'Load').fire('click'); await flush();
    button(panel, 'Change scope').fire('click'); await flush();
    const radio = find(panel, e => e.tag === 'input' && e.attrs.type === 'radio' && e.checked).map(e => e.value);
    console.log(JSON.stringify({ tablesView, area: byLabel(panel, 'Subject area')[0].value, radio,
      body: calls.filter(c => c.path === '/api/scope')[1].body }));
    """)
    assert out["tablesView"] == {"text": "HR.T*\nPerson.*", "depth": "2", "model": "models/sqlserver/AW"}
    assert out["area"] == "Sales" and out["radio"] == ["area"]
    assert out["body"]["areas"] == ["Sales"] and out["body"]["depth"] == 2


def test_add_table_requires_an_owner_resets_and_says_where_the_new_table_is():
    out = run("""
    scoped();
    const withNew = payload();
    withNew.diagram.models[0].index.push({ id: 't9', name: 'HR.New', area: '' });   // outside the loaded scope
    const replies = [[422, { error: "$.owner: '' should be non-empty; model.yaml: subject area HR lists x" }],
                     [200, withNew]];
    respond('POST /api/edit', () => replies.shift());
    const { panel } = await boot();
    button(panel, 'Add table').fire('click');
    const set = (l, v) => { byLabel(panel, l)[0].value = v; };
    set('New table schema', 'HR'); set('New table name', 'New'); set('First column name', 'id'); set('First column type', 'int');
    button(panel, 'Create table').fire('click'); await flush();
    const noOwner = { posts: edits().length, text: panel.textContent };
    set('New table owner', ' ');
    button(panel, 'Create table').fire('click'); await flush();
    const blank = edits().length;
    set('New table owner', 'hr-team');
    button(panel, 'Create table').fire('click'); await flush();
    const refused = panel.textContent;
    const det = find(panel, e => e.tag === 'details' && /Show details/.test(e.textContent))[0];
    button(panel, 'Create table').fire('click'); await flush();
    console.log(JSON.stringify({ noOwner, blank, refused, details: det ? det.textContent : null,
      text: panel.textContent, name: byLabel(panel, 'New table name')[0].value,
      owner: byLabel(panel, 'New table owner')[0].value, body: edits()[0].body }));
    """)
    assert out["noOwner"]["posts"] == 0 and "Owner is required" in out["noOwner"]["text"]
    assert "Owner (required)" in out["noOwner"]["text"] and out["blank"] == 0
    assert "not saved: $.owner: '' should be non-empty" in out["refused"]
    assert "subject area HR lists x" in out["details"]  # the whole server text, one click away
    assert out["body"]["owner"] == "hr-team"
    assert "Table HR.New added. It is outside the tables loaded; change the scope to see it." in out["text"]
    assert out["name"] == "" and out["owner"] == ""


def test_opening_another_table_clears_the_banner_and_a_restart_returns_to_the_start_screen():
    out = run("""
    scoped();
    respond('POST /api/edit', () => [500, { error: 'the file could not be written' }]);
    const { panel } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const n = byLabel(panel, 'Nullable')[0]; n.checked = true; n.fire('change'); await flush();
    const failed = panel.textContent;
    listItem(panel, 'HR.T2').fire('click'); await flush();
    button(panel, 'Discard').fire('click'); await flush();   // the field holds the unsaved value
    const opened = panel.textContent;
    respond('GET /api/diagram', () => [200, { diagram: null, needs_scope: true }]);
    sources[0].emit('error'); sources[0].emit('open'); await flush();
    console.log(JSON.stringify({ failed, opened, text: panel.textContent,
      startShown: !!button(panel, 'Load'), back: !!button(panel, 'Back to the editor') }));
    """)
    assert "the file could not be written" in out["failed"]
    assert "the file could not be written" not in out["opened"]
    assert "The editor was restarted: choose what to load again." in out["text"]
    assert out["startShown"] and not out["back"]


def test_the_primary_key_toggle_explains_itself():
    out = run("""
    scoped();
    const { panel } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    console.log(JSON.stringify({ text: panel.textContent }));
    """)
    assert out["text"].count("part of the key (combined with other key columns)") == 2  # row and new column


def test_the_first_diagram_failing_shows_a_message():
    out = run("""
    respond('GET /api/diagram', () => Promise.reject(new Error('down')));
    const { panel } = await boot();
    console.log(JSON.stringify({ text: panel.textContent, set: setCalls.length }));
    """)
    assert "The editor server is not reachable" in out["text"] and out["set"] == 0


def test_a_layout_save_that_cannot_reach_the_server_says_so_until_the_next_success():
    out = run("""
    scoped();
    const replies = [() => Promise.reject(new Error('down')), () => [200, { ok: true }]];
    respond('PUT /api/layout', () => replies.shift()());
    const { panel, root, clock } = await boot();
    const svg = find(root, e => e.tag === 'svg')[0];
    const drag = async (dx) => {
      const g = find(root, e => e.attrs.class === 'nodes')[0].children[1];
      g.fire('pointerdown', { clientX: 100, clientY: 100, pointerId: 1 });
      svg.fire('pointermove', { clientX: 100 + dx, clientY: 100 }); svg.fire('pointerup', {});
      clock.advance(500); await flush();
    };
    await drag(60);
    const failed = panel.textContent;
    await drag(30);
    console.log(JSON.stringify({ failed, after: panel.textContent, puts: count('PUT', '/api/layout') }));
    """)
    assert out["puts"] == 2
    assert "The layout could not be saved." in out["failed"]
    assert "The layout could not be saved." not in out["after"]


def test_a_restart_seen_in_an_edit_reply_says_the_edit_was_saved():
    out = run("""
    scoped();
    respond('POST /api/edit', () => [200, { diagram: null, needs_scope: true }]);
    const { panel } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const n = byLabel(panel, 'Nullable')[0]; n.checked = true; n.fire('change'); await flush();
    console.log(JSON.stringify({ text: panel.textContent, startShown: !!button(panel, 'Load') }));
    """)
    assert "The editor was restarted: your last edit was saved. Choose what to load again." in out["text"]
    assert out["startShown"]


def test_a_new_payload_keeps_the_focused_table_list_button():
    out = run("""
    scoped();
    const { panel } = await boot();
    const before = listItem(panel, 'HR.T2');
    before.focus();
    sources[0].emit('changed'); await flush();
    const after = listItem(panel, 'HR.T2');
    console.log(JSON.stringify({ same: before === after, focused: document.activeElement === before,
      attached: !!before.parentNode && !!before.parentNode.parentNode, diagrams: count('GET', '/api/diagram') }));
    """)
    assert out["diagrams"] == 2
    assert out["same"] and out["focused"] and out["attached"]


def _since_payload(js_nodes: str, count: int = 1) -> str:
    return f"""
    scoped();
    respond('GET /api/diagram', () => {{ const p = payload({{ nodes: {js_nodes} }});
      p.diagram.models[0].since = {{ nodes: ['t1'], count: {count} }}; return [200, p]; }});
    """


def test_a_since_mark_is_drawn_and_listed():
    out = run(_since_payload("""[tnode('t1', 'HR.T1', [col('t1.c1', 'c1')], { since: 'changed' }),
                                  tnode('t2', 'HR.T2', [col('t2.id', 'id')])]""") + """
    const { panel } = await boot();
    const sec = find(panel, e => (e.attrs.class || '') === 'since-section')[0];
    const lines = find(sec, e => e.tag === 'li').map(e => e.textContent);
    console.log(JSON.stringify({ title: find(sec, e => e.tag === 'h3').map(e => e.textContent), lines, hidden: sec.hidden,
      row: listItem(panel, 'HR.T1').textContent, other: listItem(panel, 'HR.T2').textContent }));
    """)
    assert out["title"] == ["Since your last save"]
    assert out["lines"] == ["◆ HR.T1 (changed)"]
    assert not out["hidden"]
    assert out["row"].startswith("◆ ") and "◆" not in out["other"]


def test_no_since_section_without_since_marks():
    out = run(_since_payload("""[tnode('t1', 'HR.T1', [col('t1.c1', 'c1')], { since: 'changed' })]""", 0) + """
    const { panel } = await boot();
    const sec = find(panel, e => (e.attrs.class || '') === 'since-section')[0];
    respond('GET /api/diagram', () => [200, payload()]);
    console.log(JSON.stringify({ hidden: sec.hidden, lines: find(sec, e => e.tag === 'li').length }));
    """)
    assert out["hidden"] is True and out["lines"] == 0


def test_a_hostile_table_name_in_the_since_list_is_text():
    out = run(_since_payload("""[tnode('t1', '<img src=x onerror=alert(1)>', [col('t1.c1', 'c1')], { since: 'added' })]""") + """
    const { panel, created } = await boot();
    const sec = find(panel, e => (e.attrs.class || '') === 'since-section')[0];
    console.log(JSON.stringify({ lines: find(sec, e => e.tag === 'li').map(e => e.textContent),
      tags: created.map(e => e.tag), attrs: [].concat(...created.map(e => Object.values(e.attrs))) }));
    """)
    assert out["lines"] == ["◆ <img src=x onerror=alert(1)> (added)"]
    assert "img" not in out["tags"]
    assert not any("<" in a for a in out["attrs"])


def test_a_column_card_shows_its_data_classification_read_only():
    out = run("""
    const withTags = () => {
      const p = payload({ nodes: [
        tnode('t1', 'HR.T1', [col('t1.c1', 'c1', { pk: true, tag: { level: 'Restricted', category: 'GovernmentID', by: 'pattern' } })],
              { status: 'changed' }),
        tnode('t2', 'HR.T2', [col('t2.id', 'id')])] });
      p.diagram.catalog = { exported_at: '2026-12-28' };
      return p;
    };
    respond('GET /api/diagram', () => [200, withTags()]);
    respond('GET /api/models', () => [200, MODELS]);
    respond('GET /api/table', () => tableReply(tableData()));
    const { panel } = await boot();
    listItem(panel, 'HR.T1').fire('click'); await flush();
    const tags = find(panel, e => /card-tag/.test(e.attrs.class || '')).map(e => e.textContent);
    console.log(JSON.stringify({ tags, inputs: byLabel(panel, 'Column classification').length }));
    """)
    assert out["tags"] == ["[Restricted · GovernmentID]"] and out["inputs"] == 0
