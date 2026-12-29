// ERD editor script: the left panel (start screen, table list, table form, hand-off) over the
// localhost server of tools/erd_server.py. The diagram on the right is window.ErdViewer.
// File content is hostile data: it reaches the page only through textContent, value and
// option values; class names and attribute names are fixed strings; id-keyed state lives in
// prototype-free dicts. Rules come only from the server: this script builds edit dicts and
// shows the server's answers.
(function (root) {
  "use strict";

  // Option values, copied from platforms/sqlserver/schema.json ($defs relationship.cardinality
  // enum): the server does not expose them.
  var CARDINALITIES = ["one-to-one", "one-to-many", "many-to-one", "many-to-many"];
  var INSTRUCTION = "Open a draft pull request for my model changes in the working tree, using the models workflow.";
  var INSTRUCTION_SAVE = "Save this session to the pull request branch, using the models workflow.";
  var DEBOUNCE = 400;
  var PK_HINT = "part of the key (combined with other key columns)";
  var PREFIX = { added: "+", changed: "~", renamed: "~", removed: "−" };

  // ---- pure helpers (node-tested) ---------------------------------------------------------
  function dict() { return Object.create(null); }
  function own(o, k) { return o !== null && typeof o === "object" && Object.prototype.hasOwnProperty.call(o, k); }
  function get(o, k) { return own(o, k) ? o[k] : undefined; }
  function pairsToMap(pairs) {
    var m = dict();
    (Array.isArray(pairs) ? pairs : []).forEach(function (p) {
      if (Array.isArray(p) && p.length === 2) m[String(p[0])] = p[1];
    });
    return m;
  }
  function one(name, value) { var f = dict(); f[name] = value; return f; }

  var TABLE_FIELDS = { description: 1, owner: 1, logical_name: 1, schema: 1, name: 1 };
  var COLUMN_FIELDS = { name: 1, type: 1, nullable: 1, description: 1, logical_name: 1, pk: 1 };
  var REL_FIELDS = { to: 1, cardinality: 1, identifying: 1, columns: 1 };
  var BOOLEAN = { nullable: 1, pk: 1, identifying: 1 };

  // The edit dict (tools/erd_edit.py) for one change in the form. ids: {model, table, column, rel}.
  function editFromField(kind, ids, value) {
    ids = ids || {};
    var dot = typeof kind === "string" ? kind.indexOf(".") : -1;
    var group = dot > 0 ? kind.slice(0, dot) : "", field = dot > 0 ? kind.slice(dot + 1) : "";
    var v = value && typeof value === "object" ? value : {};
    // A description is sent only when the person typed one.
    function withDescription(column, from) {
      if (get(from, "description")) column.description = get(from, "description");
      return column;
    }
    if (kind === "table.add") {
      var c = get(v, "column") || {};
      var out = { op: "add_table", model: ids.model, schema: get(v, "schema"), name: get(v, "name"),
                  kind: get(v, "kind"), description: get(v, "description"), owner: get(v, "owner"),
                  columns: [withDescription({ name: get(c, "name"), type: get(c, "type"), nullable: !!get(c, "nullable") }, c)],
                  primary: get(v, "pk") ? [get(c, "name")] : [] };
      if (get(v, "area")) out.area = get(v, "area");
      return out;
    }
    if (kind === "table.delete") return { op: "delete_table", id: ids.table };
    if (kind === "table.yaml") return { op: "set_table_yaml", id: ids.table, text: value };
    if (kind === "column.add") {
      return { op: "add_column", table: ids.table,
               column: withDescription({ name: get(v, "name"), type: get(v, "type"), nullable: !!get(v, "nullable"),
                                         pk: !!get(v, "pk") }, v) };
    }
    if (kind === "column.delete") return { op: "delete_column", id: ids.column };
    if (kind === "rel.add") {
      return { op: "add_relationship", table: ids.table, to: get(v, "to"), columns: pairsToMap(get(v, "columns")),
               cardinality: get(v, "cardinality"), identifying: !!get(v, "identifying") };
    }
    if (kind === "rel.delete") return { op: "delete_relationship", id: ids.rel };
    if (group === "table" && own(TABLE_FIELDS, field)) return { op: "set_table", id: ids.table, fields: one(field, value) };
    if (group === "column" && own(COLUMN_FIELDS, field)) {
      return { op: "update_column", id: ids.column, fields: one(field, own(BOOLEAN, field) ? !!value : value) };
    }
    if (group === "rel" && own(REL_FIELDS, field)) {
      var val = field === "columns" ? pairsToMap(value) : own(BOOLEAN, field) ? !!value : value;
      return { op: "update_relationship", id: ids.rel, fields: one(field, val) };
    }
    throw new Error("unknown field kind");
  }

  function same(a, b) {
    if (a === b) return true;
    return a !== null && b !== null && typeof a === "object" && typeof b === "object" &&
      JSON.stringify(a) === JSON.stringify(b);
  }

  // Fresh values overlaid with the user's unaccepted ones; a kept value that differs is a conflict.
  function mergeConflicts(pending, incoming) {
    var values = dict(), conflicts = [];
    Object.keys(incoming || {}).forEach(function (k) { values[k] = incoming[k]; });
    Object.keys(pending || {}).forEach(function (k) {
      if (!own(incoming, k) || !same(pending[k], incoming[k])) conflicts.push(k);
      values[k] = pending[k];
    });
    return { values: values, conflicts: conflicts };
  }

  // One edit in flight; a later edit of a queued field replaces it in place (latest wins).
  function createEditQueue() {
    var items = [], busy = null;
    return {
      push: function (key, edit) {
        for (var i = 0; i < items.length; i++) if (items[i].key === key) { items[i].edit = edit; return; }
        items.push({ key: key, edit: edit });
      },
      next: function () {
        if (busy || !items.length) return null;
        busy = items.shift();
        return { key: busy.key, edit: busy.edit };
      },
      done: function () { busy = null; },
      has: function (key) { return items.some(function (it) { return it.key === key; }); },
    };
  }

  var api = { editFromField: editFromField, mergeConflicts: mergeConflicts, createEditQueue: createEditQueue,
              CARDINALITIES: CARDINALITIES, INSTRUCTION: INSTRUCTION, INSTRUCTION_SAVE: INSTRUCTION_SAVE };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.ErdEditor = api;
  if (typeof document === "undefined" || !document.getElementById("panel")) return;

  // ---- DOM helpers ------------------------------------------------------------------------
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.setAttribute("class", cls);
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function clear(e) { while (e.firstChild) e.removeChild(e.firstChild); }
  function show(e, on) { e.hidden = !on; }
  function button(text, onClick, aria) {
    var b = el("button", null, text);
    b.setAttribute("type", "button");
    if (aria) b.setAttribute("aria-label", aria);
    b.addEventListener("click", function () { onClick(b); });
    return b;
  }
  function input(type, aria) {
    var i = el("input");
    i.setAttribute("type", type);
    i.setAttribute("aria-label", aria);
    return i;
  }
  function select(aria) { var s = el("select"); s.setAttribute("aria-label", aria); return s; }
  function labelled(text, control, cls) {
    var l = el("label", cls || "field");
    l.appendChild(el("span", "label-text", text));
    l.appendChild(control);
    return l;
  }
  // Options as [value, label] pairs; rebuilt only when they change. The value is kept, and
  // added as an option of its own when the list lacks it (a select cannot hold other values).
  function setOptions(sel, pairs, value) {
    var want = value === undefined ? sel.value : value;
    var list = pairs.slice();
    if (want !== "" && want !== undefined && !list.some(function (p) { return p[0] === want; })) list.push([want, want]);
    var sig = JSON.stringify(list);
    if (sel.erdOptions !== sig) {
      clear(sel);
      list.forEach(function (p) { var o = el("option", null, p[1]); o.value = p[0]; sel.appendChild(o); });
      sel.erdOptions = sig;
    }
    sel.value = want === undefined ? "" : want;
  }
  function str(v) {
    if (v === undefined || v === null) return "";
    return typeof v === "object" ? JSON.stringify(v) : String(v);
  }
  function arr(v) { return Array.isArray(v) ? v : []; }
  function isObj(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }
  function prefix(status) { return own(PREFIX, status) ? PREFIX[status] + " " : ""; }
  function errText(body) { return isObj(body) && typeof body.error === "string" ? body.error : ""; }
  function viewer() { return window.ErdViewer; }

  function call(method, url, body) {
    var opts = { method: method, headers: {} };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    return fetch(url, opts).then(function (res) {
      // A body that is not JSON answers {} (the status still tells what happened).
      return Promise.resolve().then(function () { return res.json(); }).then(function (j) { return { status: res.status, body: j }; },
                             function () { return { status: res.status, body: {} }; });
    });
  }
  function tableUrl(id) { return "/api/table?id=" + encodeURIComponent(id); }

  // ---- state ------------------------------------------------------------------------------
  var S = {
    payload: null, model: null, nodes: dict(), edges: dict(), scopeKey: null,
    layoutFor: null, layoutReady: null, lost: false, diagramSeq: 0, tableSeq: 0,
    open: null, fields: dict(), queue: createEditQueue(), colsCache: dict(), colsLoading: dict(),
    startKind: "tables", models: [], saved: dict(), nodeSig: "",
  };
  var ui = {};

  // ---- panel skeleton ---------------------------------------------------------------------
  function buildPanel() {
    var panel = document.getElementById("panel");
    ui.conn = el("div", "conn");
    ui.conn.setAttribute("aria-live", "polite");
    ui.error = el("div", "error-banner");
    ui.error.setAttribute("role", "alert");
    show(ui.error, false);
    ui.start = el("div", "start");
    ui.main = el("div", "main");
    panel.appendChild(ui.conn);
    panel.appendChild(ui.error);
    panel.appendChild(ui.start);
    panel.appendChild(ui.main);
    show(ui.main, false);

    var head = el("div", "head");
    ui.modelTitle = el("h2", "model-key");
    ui.scopeLine = el("div", "scope-line");
    var buttons = el("div", "head-buttons");
    buttons.appendChild(button("Change scope", function () {
      leaveForm(function () { closeForm("Choose a table to edit it."); showStart(); });
    }));
    buttons.appendChild(button("Propose this change", function () { toggleHandoff(ui.proposeBox); }));
    buttons.appendChild(button("Save session", function () { toggleHandoff(ui.saveBox); }));
    head.appendChild(ui.modelTitle);
    head.appendChild(ui.scopeLine);
    head.appendChild(buttons);
    ui.main.appendChild(head);
    ui.problem = el("div", "problem");
    ui.problem.setAttribute("role", "status");
    show(ui.problem, false);
    ui.main.appendChild(ui.problem);
    ui.layoutNote = el("p", "layout-note");
    ui.layoutNote.setAttribute("role", "status");
    show(ui.layoutNote, false);
    ui.main.appendChild(ui.layoutNote);
    ui.handoff = el("div", "handoff-area");
    ui.main.appendChild(ui.handoff);
    ui.proposeBox = buildHandoff("Propose this change", INSTRUCTION,
      "Paste it to the assistant: it will open the draft pull request.",
      function () { return arr(S.payload && S.payload.changed_files); });
    ui.saveBox = buildHandoff("Save this session", INSTRUCTION_SAVE,
      "Paste it to the assistant: it will save the session to the pull request.",
      function () {
        var since = arr(S.payload && S.payload.since_files);
        return since.length ? since : arr(S.payload && S.payload.changed_files);
      });

    var tables = el("div", "tables");
    tables.appendChild(el("h3", null, "Tables"));
    ui.filter = input("search", "Filter tables");
    ui.filter.setAttribute("placeholder", "Filter tables");
    ui.filter.addEventListener("input", renderList);
    tables.appendChild(ui.filter);
    ui.list = el("ul", "table-list");
    tables.appendChild(ui.list);
    ui.since = el("div", "since-section");
    ui.since.appendChild(el("h3", null, "Since your last save"));
    ui.sinceList = el("ul", "since-list");
    ui.since.appendChild(ui.sinceList);
    show(ui.since, false);
    tables.appendChild(ui.since);
    ui.stubs = el("details", "stubs");
    ui.stubsTitle = el("summary", null, "Outside the loaded scope (read only)");
    ui.stubs.appendChild(ui.stubsTitle);
    ui.stubList = el("ul", "stub-list");
    ui.stubs.appendChild(ui.stubList);
    tables.appendChild(ui.stubs);
    tables.appendChild(button("Add table", function () { toggleNewTable(true); }));
    ui.notice = el("p", "notice");
    ui.notice.setAttribute("role", "status");
    tables.appendChild(ui.notice);
    ui.newTable = el("div", "new-table");
    show(ui.newTable, false);
    tables.appendChild(ui.newTable);
    ui.main.appendChild(tables);

    ui.form = el("div", "form");
    ui.formNote = el("p", "form-note", "Choose a table to edit it.");
    ui.form.appendChild(ui.formNote);
    ui.main.appendChild(ui.form);

    var editor = document.getElementById("editor");
    ui.hint = el("div", "erd-hint", "Choose what to load on the left; the diagram appears here.");
    show(ui.hint, false);
    if (editor) editor.appendChild(ui.hint);
  }

  function setConn(text) { ui.conn.textContent = text; }
  function showError(text) { ui.error.textContent = text || ""; show(ui.error, !!text); }

  // ---- start screen -----------------------------------------------------------------------
  function showStart(note) {
    show(ui.start, true);
    show(ui.main, false);
    show(ui.hint, true);
    clear(ui.start);
    ui.start.appendChild(el("p", "loading", "Loading the models…"));
    call("GET", "/api/models").then(function (r) {
      S.models = r.status === 200 && isObj(r.body) ? arr(r.body.models).filter(isObj) : [];
      var failure = r.status === 200 ? "" : errText(r.body) || "the models could not be listed";
      renderStart([note, failure].filter(Boolean).join(" "));
    }, function () { S.models = []; renderStart([note, "the editor server is not reachable"].filter(Boolean).join(" ")); })
      .catch(report);
  }
  // The server answered "choose a scope" to a page that had one: it was restarted. afterEdit:
  // the answer came with an accepted edit, which the new server saved.
  function restarted(afterEdit) {
    closeForm("Choose a table to edit it.");
    S.payload = null;
    S.model = null;
    S.nodes = dict();
    S.nodeSig = "";
    S.layoutFor = null;
    S.layoutReady = null;
    showError("");
    layoutNote("");
    showStart(afterEdit ? "The editor was restarted: your last edit was saved. Choose what to load again."
                        : "The editor was restarted: choose what to load again.");
  }

  function renderStart(failure) {
    clear(ui.start);
    ui.start.appendChild(el("h2", null, "Choose what to load"));
    if (failure) ui.start.appendChild(el("p", "message", failure));
    var models = S.models;
    if (!models.length) { ui.start.appendChild(el("p", null, "No models found.")); return; }
    var problems = models.filter(function (m) { return m.problem; });
    if (problems.length) {
      var ul = el("ul", "model-problems");
      problems.forEach(function (m) { ul.appendChild(el("li", null, "Problem in " + str(m.key) + ": " + str(m.problem))); });
      ui.start.appendChild(ul);
    }
    var modelSel = select("Model");
    // "Change scope" opens with the scope loaded last (the choice the person made here).
    var last = S.lastSpec;
    if (last) S.startKind = last.whole_model ? "whole" : last.areas.length ? "area" : "tables";
    var preferred = (last && last.model) || S.scopeKey || str((models.filter(function (m) { return !m.problem; })[0] || models[0]).key);
    setOptions(modelSel, models.map(function (m) {
      return [str(m.key), str(m.key) + " (" + str(m.platform) + ", " + str(m.tables) + " tables)" + (m.problem ? " — has a problem" : "")];
    }), preferred);
    ui.start.appendChild(labelled("Model", modelSel));
    var info = el("p", "model-info");
    ui.start.appendChild(info);

    var kinds = el("fieldset", "scope-kinds");
    kinds.appendChild(el("legend", null, "Load"));
    var radios = dict(), wholeText = el("span");
    [["tables", "Tables by name"], ["area", "A subject area"], ["whole", null]].forEach(function (k) {
      var r = input("radio", k[1] || "Whole model");
      r.setAttribute("name", "scope-kind");
      r.value = k[0];
      r.checked = S.startKind === k[0];
      r.addEventListener("change", function () { if (r.checked) S.startKind = k[0]; });
      radios[k[0]] = r;
      var l = el("label", "radio");
      l.appendChild(r);
      l.appendChild(k[1] ? el("span", null, k[1]) : wholeText);
      kinds.appendChild(l);
    });
    ui.start.appendChild(kinds);
    var patterns = el("textarea");
    patterns.setAttribute("aria-label", "Table name patterns");
    patterns.setAttribute("rows", "4");
    patterns.setAttribute("placeholder", "One pattern per line, * as a wildcard, e.g. HumanResources.Employee*");
    patterns.addEventListener("input", function () { S.startKind = "tables"; radios.tables.checked = true; });
    ui.start.appendChild(labelled("Table names", patterns));
    var areaSel = select("Subject area");
    areaSel.addEventListener("change", function () { S.startKind = "area"; radios.area.checked = true; });
    ui.start.appendChild(labelled("Subject area", areaSel));
    var depthSel = select("Depth");
    setOptions(depthSel, [["0", "0 (only these tables)"], ["1", "1"], ["2", "2"], ["3", "3"]],
               last ? String(last.depth) : "1");
    if (last) patterns.value = last.tables.join("\n");
    ui.start.appendChild(labelled("Depth (hops of neighbours)", depthSel));

    function current() {
      return models.filter(function (m) { return str(m.key) === modelSel.value; })[0] || models[0];
    }
    function update() {
      var m = current();
      info.textContent = str(m.platform) + " · " + str(m.tables) + " tables" + (m.problem ? " · problem: " + str(m.problem) : "");
      wholeText.textContent = "The whole model: all " + str(m.tables) + " tables, at your own risk";
      var areas = isObj(m.areas) ? Object.keys(m.areas) : [];
      setOptions(areaSel, areas.map(function (a) { return [a, a]; }), areas.indexOf(areaSel.value) >= 0 ? areaSel.value : (areas[0] || ""));
    }
    modelSel.addEventListener("change", update);
    if (last && last.areas.length) setOptions(areaSel, [], last.areas[0]);
    update();

    var actions = el("div", "actions");
    var message = el("p", "message");
    message.setAttribute("role", "status");
    var anyway = null;
    function spec(allowLarge) {
      var kind = S.startKind;
      return { model: modelSel.value,
               tables: kind === "tables" ? patterns.value.split(/\r?\n/).map(function (s) { return s.trim(); }).filter(Boolean) : [],
               areas: kind === "area" && areaSel.value ? [areaSel.value] : [],
               whole_model: kind === "whole", depth: Number(depthSel.value), allow_large: !!allowLarge };
    }
    function load(allowLarge) {
      var body = spec(allowLarge);
      if (anyway) { actions.removeChild(anyway); anyway = null; }
      // An empty choice would mean the whole model to the server: ask for one instead.
      if (S.startKind === "tables" && !body.tables.length) { message.textContent = "Enter at least one table name or pattern."; return; }
      if (S.startKind === "area" && !body.areas.length) { message.textContent = "This model has no subject area to choose."; return; }
      message.textContent = "Loading…";
      loadBtn.disabled = true;
      call("POST", "/api/scope", body).then(function (r) {
        if (r.status === 200 && isObj(r.body) && isObj(r.body.diagram)) {
          message.textContent = "";
          S.scopeKey = body.model;
          S.lastSpec = { model: body.model, tables: body.tables, areas: body.areas, whole_model: body.whole_model,
                         depth: body.depth };
          // Safe without leaveForm: the start screen is reached only at boot (no form) or
          // through "Change scope", which runs leaveForm and closes the form first.
          closeForm("Choose a table to edit it.");
          enterEditor(r.body);
          return;
        }
        message.textContent = errText(r.body) || "the scope could not be loaded (" + r.status + ")";
        if (r.status === 422 && r.body && r.body.kind === "needs_confirmation") {
          anyway = button("Load anyway", function () { load(true); });
          actions.appendChild(anyway);
        }
      }, function () { message.textContent = "the editor server is not reachable"; })
        .catch(function (e) { message.textContent = "the scope could not be loaded: " + (e && e.message ? e.message : String(e)); })
        .then(function () { loadBtn.disabled = false; });
    }
    var loadBtn = button("Load", function () { load(false); });
    actions.appendChild(loadBtn);
    if (S.payload) actions.appendChild(button("Back to the editor", function () { enterEditor(S.payload); }));
    ui.start.appendChild(actions);
    ui.start.appendChild(message);
  }

  // ---- editor mode ------------------------------------------------------------------------
  function enterEditor(payload) {
    show(ui.start, false);
    show(ui.main, true);
    show(ui.hint, false);
    applyPayload(payload);
  }

  function applyPayload(p) {
    if (!isObj(p) || !isObj(p.diagram)) return;
    S.payload = p;
    var models = arr(p.diagram.models);
    S.model = models.filter(function (m) { return isObj(m) && m.key === S.scopeKey; })[0] || models[0] || null;
    if (S.model && !S.scopeKey) S.scopeKey = S.model.key;
    S.nodes = dict();
    S.edges = dict();
    if (S.model) {
      arr(S.model.nodes).forEach(function (n) { if (isObj(n) && !own(S.nodes, n.id)) S.nodes[n.id] = n; });
      arr(S.model.edges).forEach(function (e) { if (isObj(e) && !own(S.edges, e.id)) S.edges[e.id] = e; });
    }
    S.colsCache = dict();
    viewer().setDiagram(p.diagram, { keepView: true });
    renderHeader();
    renderList();
    renderHandoff();
    if (ui.newTable.erdRefresh) ui.newTable.erdRefresh();
    var sig = S.model ? str(S.model.key) + "\n" + Object.keys(S.nodes).sort().join("\n") : "";
    var changedSet = sig !== S.nodeSig;
    S.nodeSig = sig;
    if (S.model && S.layoutFor !== S.model.key) loadLayout(S.model.key);
    else if (S.model && changedSet && S.layoutReady === S.model.key) restoreLayout(S.model.key);
  }

  function renderHeader() {
    var m = S.model, sc = m && isObj(m.scope) ? m.scope : {};
    ui.modelTitle.textContent = m ? str(m.key) : "No model loaded";
    ui.scopeLine.textContent = m ? "Scope: " + (str(sc.description) || "whole model") + " · " +
      str(sc.loaded) + "/" + str(sc.total) + " tables loaded" : "";
    var problem = S.payload && S.payload.problem;
    ui.problem.textContent = problem ? "Problem: " + str(problem) + " (the diagram shows the last valid state)" : "";
    show(ui.problem, !!problem);
  }

  var SINCE = { added: true, changed: true, removed: true, renamed: true };
  function sinceOf(n) { return isObj(n) && own(SINCE, n.since) ? n.since : ""; }
  function sinceMark(n) { return sinceOf(n) ? "\u25c6 " : ""; }

  function breaking(n) { return arr(n.marks).some(function (m) { return isObj(m) && m.breaking; }) ? "⚠ " : ""; }

  // The list keeps one row per table id across payloads (keyed like syncRows), so the button
  // that has keyboard focus stays the same element; only its text and class are updated.
  function renderList() {
    clear(ui.stubList);
    var m = S.model, q = ui.filter.value.trim().toLowerCase(), stubs = 0, items = [], seen = dict();
    if (!ui.listRows) ui.listRows = dict();
    arr(m ? m.nodes : []).forEach(function (n) {
      if (!isObj(n)) return;
      var name = str(n.name);
      if (n.kind === "stub") {
        stubs++;
        ui.stubList.appendChild(el("li", "stub-item", name));
        return;
      }
      if (q && name.toLowerCase().indexOf(q) < 0) return;
      var removed = n.status === "removed", key = (removed ? "removed\n" : "table\n") + str(n.id);
      if (own(seen, key)) return;
      seen[key] = true;
      items.push({ id: key, node: n, removed: removed,
                   label: sinceMark(n) + breaking(n) + prefix(n.status) + name + (n.kind === "view" ? " (view)" : "") });
    });
    syncRows(ui.list, ui.listRows, items, function (key) {
      var li = el("li"), id = key.slice(key.indexOf("\n") + 1), item = null;
      if (key.indexOf("removed\n") === 0) item = el("span", "table-item removed");
      else item = button("", function () { openTable(id); });
      li.appendChild(item);
      return { card: li, item: item, fields: [] };
    });
    items.forEach(function (x) {
      var row = ui.listRows[x.id];
      var text = x.removed ? x.label + " (removed)" : x.label;
      if (row.item.textContent !== text) row.item.textContent = text;
      if (!x.removed) row.item.setAttribute("class", S.open && S.open.id === x.node.id ? "table-item open" : "table-item");
    });
    renderSince();
    ui.stubsTitle.textContent = "Outside the loaded scope (read only): " + stubs;
    show(ui.stubs, stubs > 0);
  }

  // The tables marked since the person's last save, one line each; hidden without any.
  function renderSince() {
    clear(ui.sinceList);
    var m = S.model, count = m && isObj(m.since) ? m.since.count : 0, n = 0;
    if (count > 0) {
      arr(m.nodes).forEach(function (t) {
        if (!sinceOf(t) || t.kind === "stub") return;
        n++;
        ui.sinceList.appendChild(el("li", null, sinceMark(t) + str(t.name) + " (" + sinceOf(t) + ")"));
      });
    }
    show(ui.since, n > 0);
  }

  // ---- layout -----------------------------------------------------------------------------
  function loadLayout(key) {
    S.layoutFor = key;
    S.layoutReady = null;
    // Without the saved layout nothing is PUT (it would wipe the places of tables outside the
    // scope): the layout stays not ready and the next payload asks again.
    function failed() { if (S.layoutFor === key) S.layoutFor = null; }
    call("GET", "/api/layout").then(function (r) {
      if (!S.model || S.model.key !== key) return;
      var layout = r.status === 200 && isObj(r.body) ? r.body.layout : null;
      if (!isObj(layout)) { failed(); return; }
      var positions = get(layout, key);
      var saved = dict();
      if (isObj(positions)) Object.keys(positions).forEach(function (id) { saved[id] = positions[id]; });
      S.saved[key] = saved;
      S.layoutReady = key;
      restoreLayout(key);
    }, failed).catch(report);
  }
  // The saved places of the tables now loaded (the viewer ignores ids it does not show). The
  // viewer's own places win: a drag whose report is still in the move debounce must not snap back.
  function restoreLayout(key) {
    var merged = dict(), saved = own(S.saved, key) ? S.saved[key] : dict(), now = viewer().getPositions() || {};
    Object.keys(saved).forEach(function (id) { merged[id] = saved[id]; });
    Object.keys(now).forEach(function (id) { merged[id] = now[id]; });
    S.saved[key] = merged;
    if (Object.keys(merged).length) viewer().setPositions(merged);
  }
  // The viewer reports the places of loaded tables only: tables outside the scope keep their
  // saved places; a loaded table missing from the report has lost its place (layout reset).
  function saveLayout(positions) {
    // Only once the saved layout of this model was read: an earlier call would overwrite it.
    if (!S.model || S.layoutReady !== S.model.key) return;
    var key = S.model.key, merged = dict(), old = own(S.saved, key) ? S.saved[key] : dict();
    Object.keys(old).forEach(function (id) { if (!own(S.nodes, id)) merged[id] = old[id]; });
    Object.keys(positions || {}).forEach(function (id) { merged[id] = positions[id]; });
    S.saved[key] = merged;
    call("PUT", "/api/layout", { model: key, positions: merged }).then(function (r) {
      layoutNote("");
      if (r.status !== 200) showError(errText(r.body) || "the layout could not be saved");
    }, function () { layoutNote("The layout could not be saved."); }).catch(report);
  }
  // A small notice, not the error banner: the next save that reaches the server clears it.
  function layoutNote(text) { ui.layoutNote.textContent = text; show(ui.layoutNote, !!text); }
  function report(e) { showError("The page hit an error: " + (e && e.message ? e.message : String(e))); }

  // ---- live updates -----------------------------------------------------------------------
  function connect() {
    if (typeof EventSource === "undefined") return;
    var es = new EventSource("/api/events");
    es.addEventListener("changed", refresh);
    es.addEventListener("error", function () {
      S.lost = true;
      setConn(es.readyState === 2 ? "connection closed, reload the page" : "connection lost, retrying");
    });
    es.addEventListener("open", function () {
      if (!S.lost) return;
      S.lost = false;
      setConn("");
      refresh();
    });
  }

  function refresh() {
    if (!S.payload) return;  // nothing loaded yet: the start screen is up
    var seq = ++S.diagramSeq;
    call("GET", "/api/diagram").then(function (r) {
      if (seq !== S.diagramSeq || r.status !== 200 || !isObj(r.body)) return;
      if (r.body.needs_scope) { restarted(); return; }
      if (!r.body.diagram) return;
      applyPayload(r.body);
      refreshOpen();
    }, function () {}).catch(report);
  }

  // ---- edits ------------------------------------------------------------------------------
  // job: {edit, ok(), fail(message)}; ok and fail run before the next edit is sent.
  function submit(key, job) {
    S.queue.push(key, job);
    pump();
  }
  function pump() {
    var item = S.queue.next();
    if (!item) return;
    var job = item.edit;
    if (job.start) job.start();
    call("POST", "/api/edit", job.edit).then(function (r) {
      if (r.status === 200) {
        showError("");
        job.ok();
        S.diagramSeq++;  // newer than any diagram GET still on its way
        if (isObj(r.body) && r.body.needs_scope) { restarted(true); return; }
        applyPayload(r.body);
        refreshOpen();
        if (job.applied) job.applied();
      } else {
        var message = errText(r.body) || "the edit failed (" + r.status + ")";
        job.fail(message);
        if (r.status !== 422) showError(message);
      }
    }, function () {
      job.fail("not saved: the editor server is not reachable");
      showError("The edit could not be sent: the editor server is not reachable.");
    }).catch(report).then(function () {
      S.queue.done();
      pump();
    });
  }

  var actionCount = 0;
  // ok runs when the server accepted the edit; applied once its diagram is shown.
  function action(kind, ids, value, msg, ok, applied) {
    var edit;
    try { edit = editFromField(kind, ids, value); } catch (e) { msg.textContent = "this cannot be saved"; return; }
    msg.textContent = "Saving…";
    submit("action " + (++actionCount), {
      edit: edit,
      ok: function () { msg.textContent = ""; if (ok) ok(); },
      applied: applied,
      fail: function (m) { explain(msg, "not saved: ", m); },
    });
  }
  // The server's message, first clause in view; when it has several ("a; b"), the whole text
  // stays one click away. The text is never shortened away.
  function explain(box, lead, message) {
    clear(box);
    var text = str(message), cut = text.indexOf("; ");
    box.appendChild(el("span", "msg-line", lead + (cut > 0 ? text.slice(0, cut) : text)));
    if (cut > 0) box.appendChild(details("Show details", text));
  }
  function details(title, text) {
    var d = el("details", "details");
    d.appendChild(el("summary", null, title));
    d.erdText = el("div", "details-text", text);
    d.appendChild(d.erdText);
    return d;
  }

  // ---- fields -----------------------------------------------------------------------------
  // field: {key, kind, ids, mode: text|check|select|yaml|pairs, els, wrap, cls, msg, read(), write(v),
  //         pending, invalid, conflict, timer}
  function register(f) {
    f.pending = false;
    f.invalid = null;
    f.conflict = false;
    f.timer = null;
    S.fields[f.key] = f;
    f.msg = el("span", "msg");
    f.msg.setAttribute("aria-live", "polite");
    if (f.mode === "text") {
      f.els[0].addEventListener("input", function () { touched(f); later(f); });
      f.els[0].addEventListener("blur", function () { if (f.timer) { clearTimeout(f.timer); f.timer = null; send(f); } });
    } else if (f.mode === "yaml") {
      f.els[0].addEventListener("input", function () { touched(f); });
      f.els[0].addEventListener("blur", function () {
        if (f.read() !== f.base) send(f);
        else if (!f.invalid) { f.pending = false; paint(f); }
      });
    } else {
      f.els.forEach(function (e) { e.addEventListener("change", function () { touched(f); send(f); }); });
    }
    return f;
  }
  function unregister(f) {
    if (f.timer) clearTimeout(f.timer);
    f.timer = null;
    if (S.fields[f.key] === f) delete S.fields[f.key];
  }
  function touched(f) { f.pending = true; f.conflict = false; paint(f); }
  function later(f) {
    if (f.timer) clearTimeout(f.timer);
    f.timer = setTimeout(function () { f.timer = null; send(f); }, DEBOUNCE);
  }
  function send(f) {
    if (S.fields[f.key] !== f) return;  // the form or row is gone
    var value = f.read(), also = [];
    var edit;
    try { edit = editFromField(f.kind, f.ids, value); } catch (e) { return; }
    if (f.kind === "rel.columns") {
      // A new target and its column mapping are checked together by the server: send both.
      var to = S.fields[relKey(f.ids.rel, "to")];
      if (to && (to.pending || to.invalid)) { edit.fields.to = to.read(); also.push(to); }
    }
    // The value is what the file holds and no other write of this field is on its way: nothing to send.
    if (!also.length && f.hasBase && same(value, f.base) && !S.queue.has(f.key) && !f.inFlight) {
      f.pending = false;
      f.invalid = null;
      paint(f);
      return;
    }
    submit(f.key, {
      edit: edit,
      start: function () { f.inFlight = (f.inFlight || 0) + 1; },
      ok: function () { f.inFlight--; accepted(f, value); also.forEach(function (o) { accepted(o, o.read()); }); },
      fail: function (message) {
        f.inFlight--;
        // The form or row is gone: the message would land on a detached element.
        if (S.fields[f.key] !== f) { showError("Not saved (" + whatOf(f) + "): " + message); return; }
        f.invalid = message;
        f.pending = true;
        paint(f);
      },
    });
  }
  function whatOf(f) {
    var row = f.ids.column ? "column " + str(f.ids.column) + ", " : f.ids.rel ? "relationship " + str(f.ids.rel) + ", " : "";
    return "table " + str(f.ids.table) + ", " + row + f.kind.slice(f.kind.indexOf(".") + 1);
  }
  function accepted(f, value) {
    f.invalid = null;
    f.conflict = false;
    f.base = value;  // what the file now holds
    f.hasBase = true;
    if (!f.timer && same(f.read(), value) && !S.queue.has(f.key)) f.pending = false;
    paint(f);
  }
  function paint(f) {
    var bad = !!f.invalid, conflict = !!f.conflict, said = [];
    if (f.wrap) f.wrap.setAttribute("class", f.cls + (bad ? " invalid" : "") + (conflict ? " conflict" : ""));
    f.els.forEach(function (e) { if (bad || conflict) e.setAttribute("aria-invalid", "true"); else e.removeAttribute("aria-invalid"); });
    // A YAML parse failure gets one plain line; the parser's own text stays in the details.
    var notYaml = bad && f.mode === "yaml" && /^the YAML does not parse/.test(str(f.invalid));
    if (bad) said.push("invalid: " + (notYaml ? "This text is not valid YAML." : f.invalid));
    if (conflict) said.push("conflict: changed on disk; your unsaved value is kept");
    f.msg.textContent = said.join(" · ");
    if (f.detail) {
      f.detail.erdText.textContent = notYaml ? str(f.invalid) : "";
      show(f.detail, notYaml);
    }
  }
  // Values the file will not get: debounced fields are sent now first, so what is left is
  // what the checks refused.
  function unsaved() {
    Object.keys(S.fields).forEach(function (k) {
      var f = S.fields[k];
      if (f.timer) { clearTimeout(f.timer); f.timer = null; send(f); }
      else if (f.mode === "yaml" && f.pending && !f.invalid && f.read() !== f.base) send(f);
    });
    return Object.keys(S.fields).map(function (k) { return S.fields[k]; }).filter(function (f) { return f.invalid; });
  }
  // Leave the open form; with refused values, ask inline first (Discard / Stay), no dialog.
  function leaveForm(go) {
    var lost = S.open ? unsaved() : [];
    if (ui.guard && ui.guard.parentNode) ui.guard.parentNode.removeChild(ui.guard);
    ui.guard = null;
    if (!lost.length) { go(); return; }
    var box = el("div", "guard");
    box.setAttribute("role", "alert");
    box.appendChild(el("p", null, lost.length + " unsaved change" + (lost.length === 1 ? "" : "s") +
                       " (refused by the checks) would be lost:"));
    var ul = el("ul", "file-list");
    lost.forEach(function (f) { ul.appendChild(el("li", null, whatOf(f) + " = " + str(f.read()))); });
    box.appendChild(ul);
    var actions = el("div", "actions");
    function done() { if (ui.guard === box) { box.parentNode.removeChild(box); ui.guard = null; } }
    actions.appendChild(button("Discard", function () { done(); go(); }));
    var stay = button("Stay", done);
    actions.appendChild(stay);
    box.appendChild(actions);
    ui.guard = box;
    ui.form.insertBefore(box, ui.form.firstChild);
    stay.focus();
  }
  // A field whose row was removed on disk, holding a value the file does not have.
  function dropped(f) {
    if (f.invalid || f.timer || (f.pending && !f.inFlight && !S.queue.has(f.key))) {
      showError("Not saved (" + whatOf(f) + "): it was removed on disk; your value was " + str(f.read()));
    }
    unregister(f);
  }
  function fieldOf(key, kind, ids, mode, control, label, msgs, cls) {
    var wrap = label === null ? null : labelled(label, control, cls || "field");
    var f = register({ key: key, kind: kind, ids: ids, mode: mode, els: [control], wrap: wrap, cls: cls || "field",
      read: function () { return mode === "check" ? !!control.checked : control.value; },
      write: function (v) { if (mode === "check") control.checked = !!v; else if (mode === "select") setOptions(control, control.erdPairs || [], str(v)); else control.value = str(v); } });
    msgs.appendChild(f.msg);
    return f;
  }

  function colKey(id, name) { return JSON.stringify(["column", id, name]); }
  function relKey(id, name) { return JSON.stringify(["rel", id, name]); }

  // Every form value of a table, keyed like the fields.
  function tableValues(t) {
    var d = isObj(t.data) ? t.data : {}, v = dict();
    var phys = isObj(get(d, "physical")) ? get(d, "physical") : {};
    var logical = isObj(get(d, "logical")) ? get(d, "logical") : {};
    v["table.logical_name"] = str(get(logical, "name"));
    v["table.description"] = str(get(d, "description"));
    v["table.owner"] = str(get(d, "owner"));
    v["table.schema"] = str(get(phys, "schema"));
    v["table.name"] = str(get(phys, "name"));
    v["table.yaml"] = str(t.text);
    var keys = isObj(get(d, "keys")) ? get(d, "keys") : {};
    var primary = arr(get(keys, "primary")).map(str);
    columnsOf(d).forEach(function (a) {
      var p = isObj(get(a.data, "physical")) ? get(a.data, "physical") : {};
      var lg = isObj(get(a.data, "logical")) ? get(a.data, "logical") : {};
      var name = str(get(p, "name"));
      v[colKey(a.id, "name")] = name;
      v[colKey(a.id, "type")] = str(get(p, "type"));
      v[colKey(a.id, "nullable")] = !!get(p, "nullable");
      v[colKey(a.id, "pk")] = primary.indexOf(name) >= 0;
      v[colKey(a.id, "description")] = str(get(a.data, "description"));
      v[colKey(a.id, "logical_name")] = str(get(lg, "name"));
    });
    relsOf(d).forEach(function (r) {
      v[relKey(r.id, "to")] = str(get(r.data, "to"));
      v[relKey(r.id, "cardinality")] = str(get(r.data, "cardinality"));
      v[relKey(r.id, "identifying")] = !!get(r.data, "identifying");
      v[relKey(r.id, "columns")] = mappingPairs(get(r.data, "columns"));
    });
    return v;
  }
  function mappingPairs(m) { return isObj(m) ? Object.keys(m).map(function (k) { return [k, str(m[k])]; }) : []; }
  // [{id, data}] of the entries of a list that have an id, first of each id only.
  function keyed(list) {
    var seen = dict(), out = [];
    arr(list).forEach(function (x) {
      if (!isObj(x)) return;
      var id = str(get(x, "id"));
      if (!id || own(seen, id)) return;
      seen[id] = true;
      out.push({ id: id, data: x });
    });
    return out;
  }
  function columnsOf(d) { return keyed(get(d, "attributes")); }
  function relsOf(d) { return keyed(get(d, "relationships")); }
  function columnNames(d) {
    return columnsOf(d).map(function (a) { var p = get(a.data, "physical"); return str(isObj(p) ? get(p, "name") : ""); }).filter(Boolean);
  }

  // ---- table form -------------------------------------------------------------------------
  function closeForm(message) {
    ui.guard = null;
    Object.keys(S.fields).forEach(function (k) { unregister(S.fields[k]); });
    S.fields = dict();
    S.open = null;
    S.tableSeq++;
    clear(ui.form);
    ui.formNote = el("p", "form-note", message);
    ui.form.appendChild(ui.formNote);
    renderList();
  }

  function openTable(id) {
    if (S.open && S.open.id === id) return;
    leaveForm(function () { showTable(id); });
  }
  function showTable(id) {
    showError("");  // a message about the table left behind no longer applies
    closeForm("Loading…");
    S.open = { id: id, known: indexIds() };
    renderList();
    refreshOpen();
  }
  function indexIds() {
    var ids = dict();
    indexPairs().forEach(function (p) { ids[p[0]] = true; });
    return ids;
  }
  // The open table is gone. If a new table now lives in its file (the id was changed in the
  // YAML), open that one; otherwise say it was removed.
  function lostTable(open) {
    var fresh = indexPairs().map(function (p) { return p[0]; }).filter(function (id) { return !own(open.known, id); });
    if (!open.lastPath || !fresh.length || fresh.length > 5) { closeForm("this table was removed"); return; }
    var left = fresh.length, found = null;
    fresh.forEach(function (id) {
      call("GET", tableUrl(id)).then(function (r) {
        if (r.status === 200 && isObj(r.body) && isObj(r.body.table) && r.body.table.path === open.lastPath) found = id;
      }, function () {}).catch(report).then(function () {
        if (--left || S.open !== open) return;
        if (found) showTable(found); else closeForm("this table was removed");
      });
    });
  }

  function refreshOpen() {
    if (!S.open) return;
    var open = S.open, seq = ++S.tableSeq;
    call("GET", tableUrl(open.id)).then(function (r) {
      if (seq !== S.tableSeq || S.open !== open) return;
      if (r.status === 404) { lostTable(open); return; }
      if (r.status !== 200 || !isObj(r.body) || !isObj(r.body.table)) return;
      if (!open.built) buildForm(open, r.body.table);
      updateForm(open, r.body.table);
      open.known = indexIds();
      open.lastPath = r.body.table.path;
    }, function () {}).catch(report);
  }

  function section(title) {
    var s = el("div", "section");
    s.appendChild(el("h3", null, title));
    return s;
  }

  function buildForm(open, t) {
    open.built = true;
    open.rows = dict();
    open.rels = dict();
    clear(ui.form);
    var ids = { table: open.id };
    open.title = el("h3", "form-title");
    ui.form.appendChild(open.title);
    open.path = el("div", "path");
    ui.form.appendChild(open.path);

    var fields = el("div", "grid");
    var msgs = el("div", "msgs");
    [["logical_name", "Logical name", "Logical name"], ["description", "Description", "Table description"],
     ["owner", "Owner", "Owner"], ["schema", "Physical schema", "Physical schema"],
     ["name", "Physical name", "Physical name"]].forEach(function (x) {
      var f = fieldOf("table." + x[0], "table." + x[0], ids, "text", input("text", x[2]), x[1], msgs);
      fields.appendChild(f.wrap);
    });
    ui.form.appendChild(fields);
    ui.form.appendChild(msgs);

    var tools = el("div", "actions");
    var yamlBox = el("textarea", "yaml");
    yamlBox.setAttribute("aria-label", "Table YAML");
    yamlBox.setAttribute("rows", "18");
    yamlBox.setAttribute("spellcheck", "false");
    var yamlWrap = el("div", "yaml-wrap");
    var yamlMsgs = el("div", "msgs");
    var yaml = register({ key: "table.yaml", kind: "table.yaml", ids: ids, mode: "yaml", els: [yamlBox], wrap: yamlWrap,
      cls: "yaml-wrap", read: function () { return yamlBox.value; },
      write: function (v) { yamlBox.value = str(v); } });
    yamlMsgs.appendChild(yaml.msg);
    yaml.detail = details("Details", "");
    show(yaml.detail, false);
    yamlMsgs.appendChild(yaml.detail);
    yamlWrap.appendChild(el("p", "hint-text", "The whole file. Leaving the box saves it. Keep the id lines as they are."));
    yamlWrap.appendChild(yamlBox);
    yamlWrap.appendChild(yamlMsgs);
    show(yamlWrap, false);
    var toggle = button("Show YAML", function () {
      var on = yamlWrap.hidden;
      show(yamlWrap, on);
      toggle.textContent = on ? "Hide YAML" : "Show YAML";
      toggle.setAttribute("aria-expanded", on ? "true" : "false");
    });
    toggle.setAttribute("aria-expanded", "false");
    tools.appendChild(toggle);
    var tableMsg = el("span", "msg");
    tools.appendChild(confirmDelete("Delete table", function () {
      action("table.delete", ids, null, tableMsg, function () { closeForm("Table deleted."); });
    }));
    tools.appendChild(tableMsg);
    ui.form.appendChild(tools);
    ui.form.appendChild(yamlWrap);

    var cols = section("Columns");
    open.colBox = el("div", "rows");
    cols.appendChild(open.colBox);
    open.removed = el("p", "removed");
    cols.appendChild(open.removed);
    cols.appendChild(newColumnForm(ids));
    ui.form.appendChild(cols);

    var rels = section("Relationships");
    open.relBox = el("div", "rows");
    rels.appendChild(open.relBox);
    rels.appendChild(newRelationshipForm(open, ids));
    ui.form.appendChild(rels);
  }

  // A delete button that asks once more inline (no dialogs).
  function confirmDelete(aria, onYes) {
    var wrap = el("span", "confirm"), extra = [];
    var del = button("Delete", function () {
      if (extra.length) return;
      show(del, false);
      var yes = button("Yes, delete", function () { reset(); onYes(); });
      var no = button("Cancel", function () { reset(); });
      extra = [el("span", "confirm-text", "Delete for good?"), yes, no];
      extra.forEach(function (e) { wrap.appendChild(e); });
      yes.focus();
    }, aria);
    function reset() {
      extra.forEach(function (e) { wrap.removeChild(e); });
      extra = [];
      show(del, true);
    }
    wrap.appendChild(del);
    return wrap;
  }

  function newColumnForm(ids) {
    var box = el("div", "new-column");
    box.appendChild(el("h3", null, "New column"));
    var name = input("text", "New column name"), type = input("text", "New column type");
    var nullable = input("checkbox", "New column nullable"), pk = input("checkbox", "New column primary key");
    var description = input("text", "New column description");
    nullable.checked = true;
    var grid = el("div", "grid");
    grid.appendChild(labelled("Name", name));
    grid.appendChild(labelled("Type", type));
    grid.appendChild(labelled("Nullable", nullable, "field check"));
    grid.appendChild(labelled("Primary key", pk, "field check"));
    grid.appendChild(el("span", "hint-text", PK_HINT));
    grid.appendChild(labelled("Description", description));
    box.appendChild(grid);
    var msg = el("span", "msg");
    msg.setAttribute("aria-live", "polite");
    box.appendChild(button("Add column", function () {
      action("column.add", ids, { name: name.value, type: type.value, nullable: nullable.checked, pk: pk.checked,
                                  description: description.value }, msg,
             function () { name.value = ""; type.value = ""; description.value = ""; nullable.checked = true; pk.checked = false; });
    }));
    box.appendChild(msg);
    return box;
  }

  function indexPairs() {
    return arr(S.model && S.model.index).filter(isObj).map(function (i) { return [str(i.id), str(i.name)]; });
  }

  // Column names of a target table, fetched once per diagram; then `done` runs.
  function targetColumns(id, done) {
    if (!id) return [];
    if (S.open && S.open.id === id && S.open.data) return columnNames(S.open.data);
    if (own(S.colsCache, id)) return S.colsCache[id];
    if (!own(S.colsLoading, id)) {
      S.colsLoading[id] = true;
      call("GET", tableUrl(id)).then(function (r) {
        delete S.colsLoading[id];
        S.colsCache[id] = r.status === 200 && isObj(r.body) && isObj(r.body.table) ? columnNames(r.body.table.data) : [];
        if (done) done();
      }, function () { delete S.colsLoading[id]; }).catch(report);
    }
    return [];
  }
  function namePairs(names) { return names.map(function (n) { return [n, n]; }); }

  function newRelationshipForm(open, ids) {
    var box = el("div", "new-rel");
    var form = el("div", "grid");
    show(form, false);
    var to = select("New relationship target"), src = select("New relationship source column");
    var dst = select("New relationship target column"), card = select("New relationship cardinality");
    var ident = input("checkbox", "New relationship identifying");
    var msg = el("span", "msg");
    msg.setAttribute("aria-live", "polite");
    function refreshOptions() {
      setOptions(to, [["", "Choose a table"]].concat(indexPairs()));
      setOptions(src, [["", "Choose a column"]].concat(namePairs(open.data ? columnNames(open.data) : [])));
      setOptions(dst, [["", "Choose a column"]].concat(namePairs(targetColumns(to.value, refreshOptions))));
    }
    open.refreshNewRel = refreshOptions;
    setOptions(card, CARDINALITIES.map(function (c) { return [c, c]; }), "many-to-one");
    to.addEventListener("change", refreshOptions);
    form.appendChild(labelled("Target table", to));
    form.appendChild(labelled("Source column", src));
    form.appendChild(labelled("Target column", dst));
    form.appendChild(labelled("Cardinality", card));
    form.appendChild(labelled("Identifying", ident, "field check"));
    var buttons = el("div", "actions");
    buttons.appendChild(button("Save relationship", function () {
      action("rel.add", ids, { to: to.value, columns: [[src.value, dst.value]], cardinality: card.value,
                               identifying: ident.checked }, msg, function () { show(form, false); });
    }));
    buttons.appendChild(button("Cancel", function () { show(form, false); msg.textContent = ""; }));
    buttons.appendChild(msg);
    form.appendChild(buttons);
    box.appendChild(button("Add relationship", function () { refreshOptions(); show(form, true); }));
    box.appendChild(form);
    return box;
  }

  function columnRow(open, id) {
    var ids = { table: open.id, column: id };
    var row = { card: el("div", "card"), fields: [] };
    var head = el("div", "card-head");
    row.mark = el("span", "mark");
    row.title = el("span", "card-title");
    head.appendChild(row.mark);
    head.appendChild(row.title);
    row.tagEl = el("span", "card-tag");   // read-only: the catalog decides, a data architect overrides
    head.appendChild(row.tagEl);
    var msg = el("span", "msg");
    head.appendChild(confirmDelete("Delete column", function () { action("column.delete", ids, null, msg); }));
    head.appendChild(msg);
    row.card.appendChild(head);
    var grid = el("div", "grid"), msgs = el("div", "msgs");
    function add(name, label, aria, mode, cls) {
      var control = input(mode === "check" ? "checkbox" : "text", aria);
      var f = fieldOf(colKey(id, name), "column." + name, ids, mode, control, label, msgs, cls);
      row.fields.push(f);
      grid.appendChild(f.wrap);
      if (name === "pk") grid.appendChild(el("span", "hint-text", PK_HINT));
    }
    add("name", "Name", "Column name", "text");
    add("type", "Type", "Column type", "text");
    add("nullable", "Nullable", "Nullable", "check", "field check");
    add("pk", "Primary key", "Primary key", "check", "field check");
    add("description", "Description", "Column description", "text");
    add("logical_name", "Logical name", "Column logical name", "text");
    row.card.appendChild(grid);
    row.card.appendChild(msgs);
    return row;
  }

  function relRow(open, id) {
    var ids = { table: open.id, rel: id };
    var row = { card: el("div", "card"), fields: [] };
    var head = el("div", "card-head");
    row.mark = el("span", "mark");
    row.title = el("span", "card-title");
    head.appendChild(row.mark);
    head.appendChild(row.title);
    var msg = el("span", "msg");
    head.appendChild(confirmDelete("Delete relationship", function () { action("rel.delete", ids, null, msg); }));
    head.appendChild(msg);
    row.card.appendChild(head);
    var grid = el("div", "grid"), msgs = el("div", "msgs");

    row.to = select("Relationship target");
    row.to.erdPairs = [["", "Choose a table"]].concat(indexPairs());
    var toField = fieldOf(relKey(id, "to"), "rel.to", ids, "select", row.to, "Target table", msgs);
    row.to.addEventListener("change", function () { updateRelOptions(open, row); });
    grid.appendChild(toField.wrap);

    // Column mapping: rows of source -> target selects, sent together as one mapping.
    row.pairBox = el("div", "pairs");
    row.pairs = [];
    var pairsWrap = el("div", "field pairs-wrap");
    pairsWrap.appendChild(el("span", "label-text", "Columns (source → target)"));
    pairsWrap.appendChild(row.pairBox);
    var pairs = register({ key: relKey(id, "columns"), kind: "rel.columns", ids: ids, mode: "pairs", els: [],
      wrap: pairsWrap, cls: "field pairs-wrap",
      read: function () {
        return row.pairs.map(function (p) { return [p.src.value, p.dst.value]; })
          .filter(function (p) { return p[0] && p[1]; });
      },
      write: function (v) { writePairs(open, row, arr(v)); } });
    row.pairField = pairs;
    msgs.appendChild(pairs.msg);
    pairsWrap.appendChild(button("Add column pair", function () { addPair(open, row); }));
    grid.appendChild(pairsWrap);
    row.fields.push(toField, pairs);

    row.cardSel = select("Cardinality");
    row.cardSel.erdPairs = CARDINALITIES.map(function (c) { return [c, c]; });
    var cardField = fieldOf(relKey(id, "cardinality"), "rel.cardinality", ids, "select", row.cardSel, "Cardinality", msgs);
    grid.appendChild(cardField.wrap);
    var identField = fieldOf(relKey(id, "identifying"), "rel.identifying", ids, "check", input("checkbox", "Identifying"),
                             "Identifying", msgs, "field check");
    grid.appendChild(identField.wrap);
    row.fields.push(cardField, identField);
    row.card.appendChild(grid);
    row.card.appendChild(msgs);
    return row;
  }

  function addPair(open, row) {
    var line = el("div", "pair");
    var p = { line: line, src: select("Source column"), dst: select("Target column") };
    line.appendChild(p.src);
    line.appendChild(el("span", "arrow", "→"));
    line.appendChild(p.dst);
    line.appendChild(button("Remove", function () {
      row.pairBox.removeChild(line);
      row.pairs = row.pairs.filter(function (x) { return x !== p; });
      touched(row.pairField);
      send(row.pairField);
    }, "Remove column pair"));
    [p.src, p.dst].forEach(function (s) {
      s.addEventListener("change", function () { touched(row.pairField); send(row.pairField); });
    });
    row.pairs.push(p);
    row.pairField.els.push(p.src, p.dst);
    row.pairBox.appendChild(line);
    updateRelOptions(open, row);
    return p;
  }
  function writePairs(open, row, pairs) {
    while (row.pairs.length > pairs.length) {
      var p = row.pairs.pop();
      row.pairBox.removeChild(p.line);
    }
    while (row.pairs.length < pairs.length) addPair(open, row);
    row.pairField.els = [];
    var lists = relOptionLists(open, row);
    row.pairs.forEach(function (p, i) {
      row.pairField.els.push(p.src, p.dst);
      setOptions(p.src, lists.sources, str(pairs[i][0]));
      setOptions(p.dst, lists.targets, str(pairs[i][1]));
    });
  }
  function relOptionLists(open, row) {
    return {
      sources: [["", "Choose a column"]].concat(namePairs(open.data ? columnNames(open.data) : [])),
      targets: [["", "Choose a column"]].concat(namePairs(targetColumns(row.to.value, function () {
        if (S.open === open && open.rels[row.id] === row) updateRelOptions(open, row);
      }))),
    };
  }
  // Option lists change; the chosen values stay (setOptions keeps a value the list lacks).
  function updateRelOptions(open, row) {
    row.to.erdPairs = [["", "Choose a table"]].concat(indexPairs());
    setOptions(row.to, row.to.erdPairs);
    var lists = relOptionLists(open, row);
    row.pairs.forEach(function (p) { setOptions(p.src, lists.sources); setOptions(p.dst, lists.targets); });
  }

  // Keyed rows: new ids get a row, gone ids lose theirs, the rest stay (focus and caret survive).
  function syncRows(box, rows, list, make) {
    var wanted = dict();
    list.forEach(function (x) { wanted[x.id] = true; });
    Object.keys(rows).forEach(function (id) {
      if (own(wanted, id)) return;
      rows[id].fields.forEach(dropped);
      box.removeChild(rows[id].card);
      delete rows[id];
    });
    var order = list.map(function (x) {
      if (!own(rows, x.id)) { rows[x.id] = make(x.id); rows[x.id].id = x.id; }
      return rows[x.id].card;
    });
    // Only rows out of place move: appending a new row leaves the others (and focus) alone.
    order.forEach(function (c, i) {
      if (box.children[i] === c) return;
      if (c.parentNode === box) box.removeChild(c);
      var ref = box.children[i];
      if (ref) box.insertBefore(c, ref); else box.appendChild(c);
    });
  }

  function updateForm(open, t) {
    open.data = isObj(t.data) ? t.data : {};
    var node = own(S.nodes, open.id) ? S.nodes[open.id] : null;
    open.title.textContent = (node ? breaking(node) + prefix(node.status) : "") + str(t.kind) + " " +
      (node ? str(node.name) : str(open.id));
    open.path.textContent = str(t.path);
    var cols = columnsOf(open.data), rels = relsOf(open.data);
    syncRows(open.colBox, open.rows, cols, function (id) { return columnRow(open, id); });
    syncRows(open.relBox, open.rels, rels, function (id) { return relRow(open, id); });

    var incoming = tableValues(t), pending = dict();
    Object.keys(S.fields).forEach(function (k) {
      var f = S.fields[k];
      if (f.pending || f.invalid) pending[k] = f.read();
    });
    var merged = mergeConflicts(pending, incoming), conflicts = dict();
    // A kept value is a conflict only when the file changed since the field last saw it (an
    // outside change), never merely because the user's typing differs from the file.
    merged.conflicts.forEach(function (k) {
      var f = S.fields[k];
      if (f.hasBase && own(incoming, k) && !same(incoming[k], f.base)) conflicts[k] = true;
    });
    Object.keys(S.fields).forEach(function (k) {
      var f = S.fields[k];
      if (own(pending, k)) {
        if (own(conflicts, k)) f.conflict = true;
        else if (same(f.read(), incoming[k])) f.conflict = false;
      } else if (own(merged.values, k) && !same(f.read(), merged.values[k])) {
        f.write(merged.values[k]);
      }
      if (own(incoming, k)) { f.base = incoming[k]; f.hasBase = true; }
      paint(f);
    });

    // Marks and titles from the diagram, which compares with main.
    var colStatus = dict(), colTag = dict(), removed = [];
    var hasCatalog = isObj(S.payload && S.payload.diagram && S.payload.diagram.catalog);
    arr(node && node.columns).forEach(function (c) {
      if (!isObj(c)) return;
      colStatus[str(c.id)] = c.status;
      colTag[str(c.id)] = isObj(c.tag) ? str(c.tag.level) + (c.tag.category ? " \u00b7 " + str(c.tag.category) : "") : "not catalogued";
      if (c.status === "removed") removed.push(str(c.name));
    });
    cols.forEach(function (c) {
      var row = open.rows[c.id], status = own(colStatus, c.id) ? colStatus[c.id] : "";
      row.mark.textContent = prefix(status) ? prefix(status) + "(" + status + ")" : "";
      row.title.textContent = incoming[colKey(c.id, "name")] || c.id;
      row.tagEl.textContent = hasCatalog && own(colTag, c.id) ? "[" + colTag[c.id] + "]" : "";
    });
    open.removed.textContent = removed.length ? "Removed since main: " + removed.join(", ") : "";
    rels.forEach(function (r) {
      var row = open.rels[r.id], edge = own(S.edges, r.id) ? S.edges[r.id] : null, to = incoming[relKey(r.id, "to")];
      var target = own(S.nodes, to) ? str(S.nodes[to].name) : to;
      row.mark.textContent = edge && prefix(edge.status) ? prefix(edge.status) + "(" + edge.status + ")" : "";
      row.title.textContent = "→ " + target;
      setOptions(row.cardSel, row.cardSel.erdPairs);
      updateRelOptions(open, row);
    });
    if (open.refreshNewRel) open.refreshNewRel();
  }

  // ---- new table --------------------------------------------------------------------------
  function toggleNewTable(on) {
    if (on) ui.notice.textContent = "";
    show(ui.newTable, on);
    if (on && !ui.newTable.erdBuilt) buildNewTable();
    if (on && ui.newTable.erdRefresh) ui.newTable.erdRefresh();
  }
  function buildNewTable() {
    ui.newTable.erdBuilt = true;
    var box = ui.newTable;
    box.appendChild(el("h3", null, "New table"));
    var grid = el("div", "grid");
    var schema = input("text", "New table schema"), name = input("text", "New table name");
    var kind = select("New table kind"), description = input("text", "New table description");
    var owner = input("text", "New table owner"), col = input("text", "First column name");
    var type = input("text", "First column type"), colDescription = input("text", "First column description"),
        nullable = input("checkbox", "First column nullable");
    var pk = input("checkbox", "First column is the primary key"), area = select("New table subject area");
    pk.checked = true;
    setOptions(kind, [["table", "table"], ["view", "view"]], "table");
    owner.setAttribute("aria-required", "true");
    var ownerMsg = el("span", "msg");
    ownerMsg.setAttribute("aria-live", "polite");
    [["Schema", schema], ["Name", name], ["Kind", kind], ["Description", description], ["Owner (required)", owner],
     ["First column name", col], ["First column type", type], ["First column description", colDescription]].forEach(function (x) {
      var l = labelled(x[0], x[1]);
      if (x[1] === owner) l.appendChild(ownerMsg);
      grid.appendChild(l);
    });
    grid.appendChild(labelled("First column nullable", nullable, "field check"));
    grid.appendChild(labelled("First column is the primary key", pk, "field check"));
    grid.appendChild(labelled("Subject area (optional)", area));
    box.appendChild(grid);
    box.erdRefresh = function () {
      var areas = S.model && isObj(S.model.areas) ? Object.keys(S.model.areas) : [];
      setOptions(area, [["", "none"]].concat(areas.map(function (a) { return [a, a]; })));
    };
    var msg = el("span", "msg");
    msg.setAttribute("aria-live", "polite");
    function reset() {
      [schema, name, description, owner, col, type, colDescription].forEach(function (i) { i.value = ""; });
      nullable.checked = false;
      pk.checked = true;
      kind.value = "table";
      area.value = "";
      ownerMsg.textContent = "";
      msg.textContent = "";
    }
    var actions = el("div", "actions");
    actions.appendChild(button("Create table", function () {
      // The owner is required by the model schema; say so here instead of a 422 about it.
      if (!owner.value.trim()) { ownerMsg.textContent = "Owner is required"; return; }
      ownerMsg.textContent = "";
      var before = dict(), label = (schema.value ? schema.value + "." : "") + name.value;
      indexPairs().forEach(function (p) { before[p[0]] = true; });
      action("table.add", { model: S.model ? S.model.key : "" },
             { schema: schema.value, name: name.value, kind: kind.value, description: description.value,
               owner: owner.value, column: { name: col.value, type: type.value, nullable: nullable.checked,
                         description: colDescription.value },
               pk: pk.checked, area: area.value }, msg, function () {
        reset();
        toggleNewTable(false);
      }, function () {
        // The diagram holding the new table has arrived: open it, or say why it is not shown.
        var added = indexPairs().filter(function (p) { return !own(before, p[0]); });
        var id = added.length === 1 ? added[0][0] : null;
        var loaded = id && own(S.nodes, id) && S.nodes[id].kind !== "stub";
        ui.notice.textContent = "Table " + label + " added." +
          (id && !loaded ? " It is outside the tables loaded; change the scope to see it." : "");
        if (loaded) openTable(id);
      });
    }));
    actions.appendChild(button("Cancel", function () { reset(); toggleNewTable(false); }));
    actions.appendChild(msg);
    box.appendChild(actions);
  }

  // ---- hand-off ---------------------------------------------------------------------------
  // Each box is independent: opening one does not close the other.
  function buildHandoff(title, instruction, note, getFiles) {
    var box = el("div", "handoff");
    show(box, false);
    ui.handoff.appendChild(box);
    box.appendChild(el("h3", null, title));
    var files = el("div", "files");
    box.appendChild(files);
    box.renderFiles = function () {
      clear(files);
      var list = getFiles();
      if (!list.length) { files.appendChild(el("p", null, "no changes yet")); return; }
      files.appendChild(el("p", null, "Changed files:"));
      var ul = el("ul", "file-list");
      list.forEach(function (f) { ul.appendChild(el("li", null, str(f))); });
      files.appendChild(ul);
    };
    var text = el("textarea", "instruction");
    text.setAttribute("aria-label", "Instruction for the assistant");
    text.setAttribute("rows", "3");
    text.readOnly = true;
    text.value = instruction;
    box.appendChild(labelled("Instruction for the assistant", text));
    var status = el("span", "msg");
    status.setAttribute("aria-live", "polite");
    var actions = el("div", "actions");
    actions.appendChild(button("Copy", function () {
      function fallback() { text.focus(); text.select(); status.textContent = "Selected: press Ctrl+C (Cmd+C) to copy."; }
      try {
        var clip = typeof navigator !== "undefined" && navigator.clipboard;
        if (!clip || typeof clip.writeText !== "function") { fallback(); return; }
        clip.writeText(instruction).then(function () { status.textContent = "Copied."; }, fallback);
      } catch (e) { fallback(); }
    }));
    actions.appendChild(button("Close", function () { show(box, false); }));
    actions.appendChild(status);
    box.appendChild(actions);
    box.appendChild(el("p", null, note));
    return box;
  }
  function renderHandoff() {
    [ui.proposeBox, ui.saveBox].forEach(function (b) { if (b && !b.hidden) b.renderFiles(); });
  }
  function toggleHandoff(box) {
    var on = box.hidden;
    if (on) box.renderFiles();
    show(box, on);
  }

  // ---- start ------------------------------------------------------------------------------
  buildPanel();
  connect();
  viewer().onMove(saveLayout);
  // Every load starts with all loaded tables shown (the editor's scope is already the choice).
  viewer().setDefaultScope("all");
  call("GET", "/api/diagram").then(function (r) {
    if (r.status === 200 && isObj(r.body) && isObj(r.body.diagram)) enterEditor(r.body);
    else showStart();
  }, function () { setConn("The editor server is not reachable; reload the page once it runs."); }).catch(report);
})(typeof globalThis !== "undefined" ? globalThis : this);
