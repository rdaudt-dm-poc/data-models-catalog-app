// ERD renderer. The diagram is untrusted: data reaches the page only through textContent,
// numeric attributes and class names chosen from the fixed maps below.
(function () {
  "use strict";
  var L = ErdLayout;
  var DETAIL_ZOOM = 0.8, MIN_K = 0.05, MAX_K = 4;
  var HEAD_H = 28, ROW_H = 18, PAD = 6, CHAR_W = 7;
  var NS = "http://www.w3.org/2000/svg";
  var PREFIX = { added: "+", changed: "~", renamed: "~", removed: "\u2212", unchanged: "" };
  var STATUS_CLASS = { added: "s-added", changed: "s-changed", renamed: "s-renamed",
                       removed: "s-removed", unchanged: "s-unchanged" };
  var LAYOUTS = [["LR", "Left to right"], ["TB", "Top down"], ["grid", "Grid"], ["area", "By subject area"]];
  var SCOPES = [["changed", "Changed only"], ["neighbours", "With neighbours"], ["all", "All loaded"]];
  var BLOCKED_ATTR = /^(href|src|style|on.*)$/i;

  var MOVE_DELAY = 500;
  // The diagram arrives from the page data (viewer) or from ErdViewer.setDiagram (editor).
  var diagram = { title: "", models: [], notes: [] }, hasDiagram = false;
  var root = document.getElementById("erd");
  var ui = {};
  // The limit comes from tools/erd_scope.py through the page data; without it, always show columns.
  var DETAIL_BELOW = Infinity;
  function dict() { return Object.create(null); }
  // `user` holds the places of nodes the user dragged (or setPositions restored): id -> {x, y}.
  var state = { mi: 0, scope: "all", layout: "LR", pos: dict(), ids: [], view: { x: 20, y: 20, k: 1 },
                selected: null, detail: true, byId: dict(), user: dict(), tags: true };
  var moveCb = null, moveTimer = null;
  // A pan or node drag is in progress: diagrams and positions arriving now wait for it to end.
  var dragging = false, deferred = [];

  // ---- small helpers -------------------------------------------------------------------
  function statusOf(s) { return STATUS_CLASS.hasOwnProperty(s) ? s : "unchanged"; }
  function prefixOf(s) { return PREFIX[statusOf(s)]; }
  // Changes since the person's last save: a text marker (never colour alone) before the label.
  var SINCE = { added: true, changed: true, removed: true, renamed: true };
  function sinceOf(x) { return x && SINCE.hasOwnProperty(x.since) ? x.since : ""; }
  function sinceMark(x) { return sinceOf(x) ? "\u25c6 " : ""; }
  function sinceClass(x) { return sinceOf(x) ? " since" : ""; }

  // Data classification from the catalog. Text, never colour alone. A column the catalog does not
  // list is "[?]": it may be new or renamed, so it is never shown as free of personal data.
  var LEVELS = { Public: 1, Internal: 1, Confidential: 1, Restricted: 1 };
  var LOUD = { Confidential: 1, Restricted: 1 };
  function hasCatalog() { return !!(diagram && diagram.catalog && typeof diagram.catalog === "object"); }
  function tagOf(c) {
    var t = c && c.tag;
    return t && typeof t === "object" && LEVELS.hasOwnProperty(t.level) ? t : null;
  }
  function tagWords(t) { return t.level + (typeof t.category === "string" && t.category ? " \u00b7 " + t.category : ""); }
  function tagText(c) {
    if (!state.tags || !hasCatalog() || c.status === "removed") return "";
    var t = tagOf(c);
    if (!t) return "  [?]";
    return t.category || LOUD.hasOwnProperty(t.level) ? "  [" + tagWords(t) + "]" : "";
  }
  function tagClass(c) {
    if (!state.tags || !hasCatalog() || c.status === "removed") return "";
    var t = tagOf(c);
    if (!t) return " tag-none";
    return LOUD.hasOwnProperty(t.level) ? " tag-" + t.level.toLowerCase() : "";
  }
  function levelText(n) {
    return state.tags && hasCatalog() && LOUD.hasOwnProperty(n.level) ? "  [" + n.level + "]" : "";
  }

  function make(tag, attrs, text, svg) {
    var e = svg ? document.createElementNS(NS, tag) : document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (BLOCKED_ATTR.test(k)) throw new Error("blocked attribute " + k);
      e.setAttribute(k, String(attrs[k]));
    });
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function svgEl(tag, attrs, text) { return make(tag, attrs, text, true); }
  // The "Show" choice a new diagram starts with: the data's default, unless the page set one.
  var startScopeChoice = null;
  function startScope(m) {
    return startScopeChoice && L.scopeOptions(m)[startScopeChoice] ? startScopeChoice : L.defaultScope(m);
  }
  function div(cls, text) { return make("div", { "class": cls }, text); }
  function clear(e) { while (e.firstChild) e.removeChild(e.firstChild); }
  function model() { return diagram.models[state.mi]; }
  function nodeById(id) { return state.byId[id]; }

  // ---- node geometry -------------------------------------------------------------------
  function columnLabel(c) {
    return sinceMark(c) + prefixOf(c.status) + (c.pk ? "PK " : "") + c.name + (c.nullable ? "?" : "") + "  " + c.type + tagText(c);
  }
  function titleLabel(n) {
    var breaking = (n.marks || []).some(function (m) { return m.breaking; });
    return sinceMark(n) + (breaking ? "\u26a0" : "") + prefixOf(n.status) + n.name + levelText(n);
  }
  function fullSize(n) {
    var longest = titleLabel(n).length + 2;
    (n.columns || []).forEach(function (c) { longest = Math.max(longest, columnLabel(c).length); });
    return { w: Math.min(360, Math.max(150, longest * CHAR_W + 2 * PAD)),
             h: HEAD_H + (n.kind === "stub" ? 1 : (n.columns || []).length) * ROW_H + PAD };
  }
  function drawnHeight(n, full) { return n.kind === "stub" || showColumns(n) ? full.h : HEAD_H; }
  function showColumns(n) {
    var m = model(), loaded = m.scope && m.scope.loaded || m.nodes.length;
    return loaded <= DETAIL_BELOW || state.view.k >= DETAIL_ZOOM || state.selected === n.id;
  }

  // ---- layout and drawing --------------------------------------------------------------
  // keepUser: nodes the user placed keep their places; everything else takes the layout.
  function relayout(keepUser) {
    var m = model();
    state.byId = dict();
    m.nodes.forEach(function (n) { state.byId[n.id] = n; });
    // Placements dropped here change what getPositions returns: tell the onMove listener.
    var had = Object.keys(state.user).length;
    if (!keepUser) state.user = dict();
    Object.keys(state.user).forEach(function (id) { if (!state.byId[id]) delete state.user[id]; });
    if (had && Object.keys(state.user).length !== had) scheduleMove();
    state.ids = L.visible(m, state.scope);
    var shown = dict();
    state.ids.forEach(function (id) { shown[id] = true; });
    var nodes = state.ids.map(function (id) { var s = fullSize(nodeById(id)); return { id: id, w: s.w, h: s.h }; });
    var edges = m.edges.filter(function (e) { return shown[e.from] && shown[e.to]; });
    var laid;
    if (state.layout === "grid") laid = L.grid(nodes);
    else if (state.layout === "area") laid = L.byArea(nodes, m.areas);
    else laid = L.layered(nodes, edges, state.layout);
    state.pos = L.mergePositions(state.user, nodes, laid);
    state.edges = edges;
  }

  function applyView() {
    var v = state.view;
    ui.world.setAttribute("transform", "translate(" + v.x + " " + v.y + ") scale(" + v.k + ")");
  }

  function drawNode(id) {
    var n = nodeById(id), p = state.pos[id], full = { h: p.h };
    var g = svgEl("g", { "class": L.nodeClass(n, state.selected === id),
                         transform: "translate(" + p.x + " " + p.y + ")" });
    var h = drawnHeight(n, full);
    g.appendChild(svgEl("rect", { "class": "box", width: p.w, height: h, rx: 4 }));
    g.appendChild(svgEl("text", { "class": "title" + sinceClass(n), x: PAD, y: 18 }, titleLabel(n)));
    if (n.kind === "stub") {
      g.appendChild(svgEl("text", { "class": "col stublabel", x: PAD, y: HEAD_H + 14 }, "outside scope"));
    } else if (showColumns(n)) {
      g.appendChild(svgEl("line", { "class": "rule", x1: 0, y1: HEAD_H, x2: p.w, y2: HEAD_H }));
      (n.columns || []).forEach(function (c, i) {
        var cs = statusOf(c.status);
        g.appendChild(svgEl("text", { "class": "col " + STATUS_CLASS[cs] + sinceClass(c) + tagClass(c), x: PAD, y: HEAD_H + 14 + i * ROW_H },
                            columnLabel(c)));
      });
    }
    g.addEventListener("pointerdown", function (ev) { startNodeDrag(ev, id, g); });
    return g;
  }

  function anchor(p, tx, ty) {
    var cx = p.x + p.w / 2, cy = p.y + HEAD_H / 2, dx = tx - cx, dy = ty - cy;
    if (!dx && !dy) return { x: cx, y: cy };
    var s = Math.min(dx ? (p.w / 2) / Math.abs(dx) : Infinity, dy ? (HEAD_H / 2) / Math.abs(dy) : Infinity);
    return { x: cx + dx * Math.min(1, s), y: cy + dy * Math.min(1, s) };
  }

  function drawEdge(e) {
    var a = state.pos[e.from], b = state.pos[e.to], st = statusOf(e.status);
    var cls = "edge " + STATUS_CLASS[st] + (e.kind === "depends_on" ? " dep" : "") + sinceClass(e);
    var g = svgEl("g", { "class": cls });
    if (e.from === e.to) {
      var x = a.x + a.w, y = a.y + 6;
      g.appendChild(svgEl("path", { d: "M " + x + " " + y + " h 28 v 18 h -28" }));
      return g;
    }
    var from = anchor(a, b.x + b.w / 2, b.y + HEAD_H / 2), to = anchor(b, a.x + a.w / 2, a.y + HEAD_H / 2);
    g.appendChild(svgEl("line", { x1: from.x, y1: from.y, x2: to.x, y2: to.y }));
    var ang = Math.atan2(to.y - from.y, to.x - from.x), c = Math.cos(ang), s = Math.sin(ang);
    function pt(px, py, ox, oy) { return (px + c * ox - s * oy) + " " + (py + s * ox + c * oy); }
    if (e.kind === "depends_on") {
      g.appendChild(svgEl("path", { d: "M " + pt(to.x, to.y, -10, -5) + " L " + to.x + " " + to.y + " L " + pt(to.x, to.y, -10, 5) }));
    } else {
      // crow's foot (many) at the referencing table, a bar (one) at the referenced table
      g.appendChild(svgEl("path", { d: "M " + pt(from.x, from.y, 12, -6) + " L " + from.x + " " + from.y +
                                    " L " + pt(from.x, from.y, 12, 6) + " M " + from.x + " " + from.y +
                                    " L " + pt(from.x, from.y, 12, 0) }));
      g.appendChild(svgEl("line", { x1: pt(to.x, to.y, -8, -6).split(" ")[0], y1: pt(to.x, to.y, -8, -6).split(" ")[1],
                                    x2: pt(to.x, to.y, -8, 6).split(" ")[0], y2: pt(to.x, to.y, -8, 6).split(" ")[1] }));
    }
    var tip = (e.kind === "depends_on" ? "depends on" : (e.cardinality || ""));
    var mid = svgEl("text", { "class": "elabel", x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 - 3 },
                    (sinceMark(e) + prefixOf(e.status) + " " + tip).trim());
    g.appendChild(mid);
    return g;
  }

  function redrawEdges() {
    clear(ui.edges);
    state.edges.forEach(function (e) {
      if (state.pos[e.from] && state.pos[e.to]) ui.edges.appendChild(drawEdge(e));
    });
  }

  function redraw() {
    state.detail = detailNow();
    clear(ui.nodes);
    state.ids.forEach(function (id) { ui.nodes.appendChild(drawNode(id)); });
    redrawEdges();
    applyView();
    renderBanner();
  }

  function detailNow() { return state.view.k >= DETAIL_ZOOM; }

  // ---- view: pan, zoom, drag, fit ------------------------------------------------------
  function svgPoint(ev) {
    var r = ui.svg.getBoundingClientRect();
    return { x: ev.clientX - r.left, y: ev.clientY - r.top };
  }
  function startPan(ev) {
    if (ev.target !== ui.svg && ev.target !== ui.bg) return;
    var start = svgPoint(ev), orig = { x: state.view.x, y: state.view.y };
    ui.svg.setPointerCapture(ev.pointerId);
    function move(e2) {
      var p = svgPoint(e2);
      state.view.x = orig.x + p.x - start.x;
      state.view.y = orig.y + p.y - start.y;
      applyView();
    }
    function up() {
      ui.svg.removeEventListener("pointermove", move);
      ui.svg.removeEventListener("pointerup", up);
      ui.svg.removeEventListener("pointercancel", up);
      dragging = false;
      if (Math.abs(state.view.x - orig.x) < 3 && Math.abs(state.view.y - orig.y) < 3) select(null);
      applyDeferred();
    }
    dragging = true;
    ui.svg.addEventListener("pointermove", move);
    ui.svg.addEventListener("pointerup", up);
    ui.svg.addEventListener("pointercancel", up);
  }
  function startNodeDrag(ev, id, g) {
    ev.stopPropagation();
    var start = svgPoint(ev), p = state.pos[id], orig = { x: p.x, y: p.y }, moved = false;
    ui.svg.setPointerCapture(ev.pointerId);
    function move(e2) {
      var q = svgPoint(e2), dx = (q.x - start.x) / state.view.k, dy = (q.y - start.y) / state.view.k;
      if (Math.abs(dx) + Math.abs(dy) > 2) moved = true;
      p.x = orig.x + dx;
      p.y = orig.y + dy;
      g.setAttribute("transform", "translate(" + p.x + " " + p.y + ")");
      redrawEdges();
    }
    function up() {
      ui.svg.removeEventListener("pointermove", move);
      ui.svg.removeEventListener("pointerup", up);
      ui.svg.removeEventListener("pointercancel", up);
      dragging = false;
      if (!moved) select(id);
      else { state.user[id] = { x: p.x, y: p.y }; scheduleMove(); }
      applyDeferred();
    }
    dragging = true;
    ui.svg.addEventListener("pointermove", move);
    ui.svg.addEventListener("pointerup", up);
    ui.svg.addEventListener("pointercancel", up);
  }
  function zoomAt(factor, px, py) {
    var v = state.view, k = Math.max(MIN_K, Math.min(MAX_K, v.k * factor)), f = k / v.k;
    v.x = px - (px - v.x) * f;
    v.y = py - (py - v.y) * f;
    v.k = k;
    if (detailNow() !== state.detail) redraw(); else applyView();
  }
  function fit(initial) {
    var r = ui.svg.getBoundingClientRect(), changed = {};
    (model().changed || []).forEach(function (id) { changed[id] = true; });
    var boxes = state.ids.map(function (id) { return state.pos[id]; });
    var focus = initial ? state.ids.filter(function (id) { return changed[id]; }).map(function (id) { return state.pos[id]; }) : [];
    var v = L.viewFor({ w: r.width, h: r.height }, boxes, focus);
    // The Fit button always fits everything; only the first view may floor the scale.
    if (!initial && boxes.length && r.width && r.height) v = L.viewFor({ w: r.width, h: r.height }, boxes, null, true);
    state.view = { x: v.x, y: v.y, k: Math.max(MIN_K, v.k) };
    redraw();
  }

  // ---- selection and side list ---------------------------------------------------------
  function select(id) {
    state.selected = id;
    redraw();
    renderSide();
  }
  function renderSide() {
    clear(ui.side);
    var n = state.selected && nodeById(state.selected);
    ui.side.setAttribute("class", n ? "side open" : "side");
    if (!n) return;
    ui.side.appendChild(div("side-title", titleLabel(n)));
    ui.side.appendChild(div("side-sub", n.kind + " \u00b7 " + n.status));
    if (sinceOf(n)) ui.side.appendChild(div("side-row since", "\u25c6 since your last save: " + sinceOf(n)));
    ui.side.appendChild(div("side-head", "Changes"));
    if (!(n.marks || []).length) ui.side.appendChild(div("side-row", "none"));
    (n.marks || []).forEach(function (m) {
      ui.side.appendChild(div("side-row", (m.breaking ? "\u26a0 " : "") + m.kind + " " + m.element +
                              (m.detail ? ": " + m.detail : "")));
    });
    if (hasCatalog()) {
      ui.side.appendChild(div("side-head", "Data classification"));
      var listed = (n.columns || []).filter(function (c) { return c.status !== "removed"; });
      if (!listed.length) ui.side.appendChild(div("side-row", "no columns"));
      listed.forEach(function (c) {
        var t = tagOf(c);
        ui.side.appendChild(div("side-row", c.name + ": " + (t ? tagWords(t) : "not catalogued")));
      });
    }
    ui.side.appendChild(div("side-head", "Impact"));
    if (!(n.impact || []).length) ui.side.appendChild(div("side-row", "none"));
    (n.impact || []).forEach(function (h) {
      ui.side.appendChild(div("side-row", L.impactText(h)));
    });
  }

  // ---- toolbar -------------------------------------------------------------------------
  function option(sel, value, label) {
    var o = make("option", {}, label);
    o.value = value;
    sel.appendChild(o);
  }
  function picker(label, pairs, current, onChange) {
    var wrap = make("label", { "class": "picker" }, label + " ");
    var sel = make("select");
    pairs.forEach(function (p) { option(sel, p[0], p[1]); });
    sel.value = current;
    sel.addEventListener("change", function () { onChange(sel.value); });
    wrap.appendChild(sel);
    return { wrap: wrap, sel: sel };
  }
  function reset(scope, keepUser) {
    state.selected = null;
    state.scope = scope;
    ui.scope.sel.value = scope;
    updateScopeOptions();
    relayout(keepUser);
    renderSide();
    fit(true);
  }
  function renderBanner() {
    clear(ui.banner);
    ui.banner.appendChild(div("banner-main", L.bannerText(model(), state.ids)));
  }
  function updateScopeOptions() {
    var enabled = L.scopeOptions(model());
    Array.prototype.forEach.call(ui.scope.sel.options, function (o) { o.disabled = !enabled[o.value]; });
  }
  function renderSearch() {
    clear(ui.results);
    var found = L.search(model(), ui.query.value);
    ui.results.setAttribute("class", found.length ? "results open" : "results");
    found.forEach(function (r) {
      var row = div(r.loaded ? "result" : "result not-loaded", r.name + (r.loaded ? "" : "  not loaded: widen the scope"));
      if (r.loaded) row.addEventListener("click", function () { goTo(r.id); });
      ui.results.appendChild(row);
    });
  }
  function goTo(id) {
    ui.results.setAttribute("class", "results");
    // Widening the filter shows more tables; places the user gave them stay.
    if (state.ids.indexOf(id) < 0) { state.scope = "all"; ui.scope.sel.value = "all"; updateScopeOptions(); relayout(true); }
    state.selected = id;
    var p = state.pos[id], r = ui.svg.getBoundingClientRect();
    state.view.x = r.width / 2 - (p.x + p.w / 2) * state.view.k;
    state.view.y = r.height / 2 - (p.y + p.h / 2) * state.view.k;
    redraw();
    renderSide();
  }
  function switchModel(i) {
    state.mi = Number(i);
    ui.query.value = "";
    renderSearch();
    reset(startScope(model()));
  }

  function modelPairs() { return diagram.models.map(function (m, i) { return [String(i), m.key]; }); }
  function modelKeys() { return diagram.models.map(function (m) { return m.key; }); }
  // Notes sit between the banner and the stage; replaced as a set (before the stage exists they
  // are appended, which is the same place because the stage is appended right after).
  function setNotes(texts) {
    ui.notes.forEach(function (e) { root.removeChild(e); });
    ui.notes = texts.map(function (t) {
      var e = div("note", t);
      if (ui.stage.parentNode === root) root.insertBefore(e, ui.stage); else root.appendChild(e);
      return e;
    });
  }

  function build() {
    var bar = div("bar");
    ui.title = div("bar-title", diagram.title);
    bar.appendChild(ui.title);
    if (diagram.models.length > 1) {
      ui.models = picker("Model", modelPairs(), String(state.mi), switchModel);
      bar.appendChild(ui.models.wrap);
    }
    // A filter hides tables, it does not move them: user places (also of hidden tables) stay.
    ui.scope = picker("Show", SCOPES, state.scope, function (v) { reset(v, true); });
    ui.layout = picker("Layout", LAYOUTS, state.layout, function (v) { state.layout = v; reset(state.scope); });
    bar.appendChild(ui.scope.wrap);
    bar.appendChild(ui.layout.wrap);
    if (hasCatalog()) {
      var tagBox = make("input", { type: "checkbox", "aria-label": "Show data classification" });
      tagBox.checked = state.tags;
      tagBox.addEventListener("change", function () { state.tags = tagBox.checked; reset(state.scope, true); });
      var tagLabel = make("label", { "class": "picker" });
      tagLabel.appendChild(tagBox);
      tagLabel.appendChild(make("span", {}, " Data classification"));
      bar.appendChild(tagLabel);
    }
    var fitBtn = make("button", { type: "button" }, "Fit");
    fitBtn.addEventListener("click", function () { fit(false); });
    bar.appendChild(fitBtn);
    ui.query = make("input", { type: "search", placeholder: "Search tables", "aria-label": "Search tables" });
    ui.query.addEventListener("input", renderSearch);
    var box = div("searchbox");
    box.appendChild(ui.query);
    ui.results = div("results");
    box.appendChild(ui.results);
    bar.appendChild(box);
    root.appendChild(bar);

    ui.banner = div("banner");
    root.appendChild(ui.banner);
    ui.notes = [];
    var stage = div("stage");
    ui.stage = stage;
    setNotes(diagram.notes || []);
    ui.svg = svgEl("svg", { "class": "canvas", role: "img", "aria-label": "Entity relationship diagram" });
    ui.bg = svgEl("rect", { "class": "bg", width: "100%", height: "100%" });
    ui.world = svgEl("g", { "class": "world" });
    ui.edges = svgEl("g", { "class": "edges" });
    ui.nodes = svgEl("g", { "class": "nodes" });
    ui.world.appendChild(ui.edges);
    ui.world.appendChild(ui.nodes);
    ui.svg.appendChild(ui.bg);
    ui.svg.appendChild(ui.world);
    ui.svg.addEventListener("pointerdown", startPan);
    ui.svg.addEventListener("wheel", function (ev) {
      ev.preventDefault();
      var p = svgPoint(ev);
      zoomAt(ev.deltaY < 0 ? 1.15 : 1 / 1.15, p.x, p.y);
    }, { passive: false });
    stage.appendChild(ui.svg);
    ui.side = div("side");
    stage.appendChild(ui.side);
    root.appendChild(stage);
    root.appendChild(legend());
  }

  function legend() {
    var box = div("legend");
    [["+", "added", "s-added"], ["~", "changed", "s-changed"], ["\u2212", "removed", "s-removed"],
     ["\u26a0", "breaking", "s-changed"]].forEach(function (i) {
      var item = div("legend-item " + i[2]);
      item.textContent = i[0] + " " + i[1];
      box.appendChild(item);
    });
    box.appendChild(div("legend-item", "PK primary key \u00b7 ? nullable \u00b7 dashed = removed or not loaded"));
    if (hasCatalog()) {
      var when = typeof diagram.catalog.exported_at === "string" ? diagram.catalog.exported_at : "an unknown date";
      box.appendChild(div("legend-item", "[Level \u00b7 Category] from the data catalog exported " + when +
                          " \u00b7 [?] not in the catalog \u00b7 no tag = Public or Internal"));
    } else {
      box.appendChild(div("legend-item", "No data catalog: classification is not shown"));
    }
    return box;
  }

  // ---- outside API ---------------------------------------------------------------------
  function finite(v) { return typeof v === "number" && Number.isFinite(v); }

  function scheduleMove() {
    if (moveTimer) clearTimeout(moveTimer);
    moveTimer = setTimeout(function () {
      moveTimer = null;
      if (moveCb) moveCb(getPositions());
    }, MOVE_DELAY);
  }
  function getPositions() {
    var out = dict();
    Object.keys(state.user).forEach(function (id) { out[id] = [state.user[id].x, state.user[id].y]; });
    return out;
  }
  // Work that arrived during a pan or drag runs when it ends, in order (only the newest diagram).
  function defer(kind, a, b) {
    if (kind === "d") deferred = deferred.filter(function (d) { return d.kind !== "d"; });
    deferred.push({ kind: kind, a: a, b: b });
  }
  function applyDeferred() {
    var todo = deferred;
    deferred = [];
    todo.forEach(function (d) { if (d.kind === "d") setDiagram(d.a, d.b); else setPositions(d.a); });
  }
  function setPositions(map) {
    if (!map || typeof map !== "object") return;
    if (dragging) { defer("p", map); return; }
    Object.keys(map).forEach(function (id) {
      var v = map[id];
      if (!Array.isArray(v) || !finite(v[0]) || !finite(v[1])) return;
      if (hasDiagram && diagram.models.length && !state.byId[id]) return;  // unknown id
      state.user[id] = { x: v[0], y: v[1] };
    });
    if (hasDiagram && diagram.models.length) { relayout(true); redraw(); }
  }

  // Show a diagram. With keepView, a diagram shown before keeps its user-placed nodes, pan and
  // zoom, layout and scope choice, search text and selection; the first diagram gets the normal fit.
  function setDiagram(next, opts) {
    if (!next || !Array.isArray(next.models)) return;
    if (dragging) { defer("d", next, opts); return; }
    var keep = !!(opts && opts.keepView) && hasDiagram && diagram.models.length > 0 && !!ui.svg;
    var prevKey = keep ? diagram.models[state.mi].key : null, prevKeys = keep ? modelKeys() : [];
    var first = !hasDiagram;
    diagram = next;
    hasDiagram = true;
    DETAIL_BELOW = diagram.limits && diagram.limits.detail_below >= 0 ? diagram.limits.detail_below : Infinity;
    var idx = -1;
    if (keep) diagram.models.forEach(function (m, i) { if (idx < 0 && m.key === prevKey) idx = i; });
    // The toolbar appears or disappears with a second model: that one case needs a rebuild.
    keep = idx >= 0 && (prevKeys.length > 1) === (diagram.models.length > 1);
    if (keep) { state.mi = idx; updateChrome(prevKeys); return; }
    state.mi = 0;
    clear(root);
    ui = {};
    build();
    if (!diagram.models.length) {
      ui.banner.textContent = "No models to show.";
      return;
    }
    reset(startScope(model()), first);
  }

  // A later diagram: the toolbar and svg stay (focus, caret, open pickers, scroll survive);
  // only the title, notes, model list, search results and the drawing change.
  function updateChrome(prevKeys) {
    ui.title.textContent = diagram.title === undefined || diagram.title === null ? "" : String(diagram.title);
    var notes = diagram.notes || [], same = notes.length === ui.notes.length;
    ui.notes.forEach(function (e, i) { if (same && e.textContent !== String(notes[i])) same = false; });
    if (!same) setNotes(notes);
    var keys = modelKeys();
    if (ui.models && (keys.length !== prevKeys.length || keys.some(function (k, i) { return k !== prevKeys[i]; }))) {
      clear(ui.models.sel);
      modelPairs().forEach(function (p) { option(ui.models.sel, p[0], p[1]); });
    }
    if (ui.models) ui.models.sel.value = String(state.mi);
    renderSearch();
    updateScopeOptions();
    if (!L.scopeOptions(model())[state.scope]) { state.scope = startScope(model()); ui.scope.sel.value = state.scope; }
    relayout(true);
    if (state.selected && !state.byId[state.selected]) state.selected = null;
    redraw();
    var top = ui.side.scrollTop;
    renderSide();
    ui.side.scrollTop = top;
  }

  var dataElement = document.getElementById("erd-data");
  if (dataElement) {
    setDiagram(JSON.parse(document.getElementById("erd-data").textContent));
  } else {
    build();
    ui.banner.textContent = "Waiting for a diagram.";
  }
  window.ErdViewer = { setDiagram: setDiagram, getPositions: getPositions, setPositions: setPositions,
                       onMove: function (cb) { moveCb = typeof cb === "function" ? cb : null; },
                       // The "Show" choice every new diagram starts with (changed | neighbours | all).
                       setDefaultScope: function (s) { startScopeChoice = s === "changed" || s === "neighbours" || s === "all" ? s : null; } };
})();
