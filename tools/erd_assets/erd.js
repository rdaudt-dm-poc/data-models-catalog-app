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

  var diagram = JSON.parse(document.getElementById("erd-data").textContent);
  var root = document.getElementById("erd");
  var ui = {};
  // The limit comes from tools/erd_scope.py through the page data; without it, always show columns.
  var DETAIL_BELOW = diagram.limits && diagram.limits.detail_below >= 0 ? diagram.limits.detail_below : Infinity;
  function dict() { return Object.create(null); }
  var state = { mi: 0, scope: "all", layout: "LR", pos: dict(), ids: [], view: { x: 20, y: 20, k: 1 },
                selected: null, detail: true, byId: dict() };

  // ---- small helpers -------------------------------------------------------------------
  function statusOf(s) { return STATUS_CLASS.hasOwnProperty(s) ? s : "unchanged"; }
  function prefixOf(s) { return PREFIX[statusOf(s)]; }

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
  function div(cls, text) { return make("div", { "class": cls }, text); }
  function clear(e) { while (e.firstChild) e.removeChild(e.firstChild); }
  function fmt(n) { return Number(n).toLocaleString("en-US"); }
  function model() { return diagram.models[state.mi]; }
  function nodeById(id) { return state.byId[id]; }

  // ---- node geometry -------------------------------------------------------------------
  function columnLabel(c) {
    return prefixOf(c.status) + (c.pk ? "PK " : "") + c.name + (c.nullable ? "?" : "") + "  " + c.type;
  }
  function titleLabel(n) {
    var breaking = (n.marks || []).some(function (m) { return m.breaking; });
    return (breaking ? "\u26a0" : "") + prefixOf(n.status) + n.name;
  }
  function fullSize(n) {
    var longest = titleLabel(n).length + 2;
    (n.columns || []).forEach(function (c) { longest = Math.max(longest, columnLabel(c).length); });
    return { w: Math.min(360, Math.max(150, longest * CHAR_W + 2 * PAD)),
             h: HEAD_H + (n.columns || []).length * ROW_H + PAD };
  }
  function drawnHeight(n, full) { return showColumns(n) ? full.h : HEAD_H; }
  function showColumns(n) {
    var m = model(), loaded = m.scope && m.scope.loaded || m.nodes.length;
    return loaded <= DETAIL_BELOW || state.view.k >= DETAIL_ZOOM || state.selected === n.id;
  }

  // ---- layout and drawing --------------------------------------------------------------
  function relayout() {
    var m = model();
    state.byId = dict();
    m.nodes.forEach(function (n) { state.byId[n.id] = n; });
    state.ids = L.visible(m, state.scope);
    var shown = dict();
    state.ids.forEach(function (id) { shown[id] = true; });
    var nodes = state.ids.map(function (id) { var s = fullSize(nodeById(id)); return { id: id, w: s.w, h: s.h }; });
    var edges = m.edges.filter(function (e) { return shown[e.from] && shown[e.to]; });
    if (state.layout === "grid") state.pos = L.grid(nodes);
    else if (state.layout === "area") state.pos = L.byArea(nodes, m.areas);
    else state.pos = L.layered(nodes, edges, state.layout);
    state.edges = edges;
  }

  function applyView() {
    var v = state.view;
    ui.world.setAttribute("transform", "translate(" + v.x + " " + v.y + ") scale(" + v.k + ")");
  }

  function drawNode(id) {
    var n = nodeById(id), p = state.pos[id], st = statusOf(n.status), full = { h: p.h };
    var g = svgEl("g", { "class": "node " + STATUS_CLASS[st] + (n.kind === "stub" ? " stub" : "") +
                           (state.selected === id ? " selected" : ""),
                         transform: "translate(" + p.x + " " + p.y + ")" });
    var h = drawnHeight(n, full);
    g.appendChild(svgEl("rect", { "class": "box", width: p.w, height: h, rx: 4 }));
    g.appendChild(svgEl("text", { "class": "title", x: PAD, y: 18 }, titleLabel(n)));
    if (showColumns(n)) {
      g.appendChild(svgEl("line", { "class": "rule", x1: 0, y1: HEAD_H, x2: p.w, y2: HEAD_H }));
      (n.columns || []).forEach(function (c, i) {
        var cs = statusOf(c.status);
        g.appendChild(svgEl("text", { "class": "col " + STATUS_CLASS[cs], x: PAD, y: HEAD_H + 14 + i * ROW_H },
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
    var cls = "edge " + STATUS_CLASS[st] + (e.kind === "depends_on" ? " dep" : "");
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
                    (prefixOf(e.status) + " " + tip).trim());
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
      if (Math.abs(state.view.x - orig.x) < 3 && Math.abs(state.view.y - orig.y) < 3) select(null);
    }
    ui.svg.addEventListener("pointermove", move);
    ui.svg.addEventListener("pointerup", up);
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
      if (!moved) select(id);
    }
    ui.svg.addEventListener("pointermove", move);
    ui.svg.addEventListener("pointerup", up);
  }
  function zoomAt(factor, px, py) {
    var v = state.view, k = Math.max(MIN_K, Math.min(MAX_K, v.k * factor)), f = k / v.k;
    v.x = px - (px - v.x) * f;
    v.y = py - (py - v.y) * f;
    v.k = k;
    if (detailNow() !== state.detail) redraw(); else applyView();
  }
  function fit() {
    var r = ui.svg.getBoundingClientRect(), minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    state.ids.forEach(function (id) {
      var p = state.pos[id];
      minX = Math.min(minX, p.x); minY = Math.min(minY, p.y);
      maxX = Math.max(maxX, p.x + p.w); maxY = Math.max(maxY, p.y + p.h);
    });
    if (!state.ids.length || !r.width || !r.height) { state.view = { x: 20, y: 20, k: 1 }; redraw(); return; }
    var k = Math.min(1, (r.width - 40) / (maxX - minX), (r.height - 40) / (maxY - minY));
    k = Math.max(MIN_K, k);
    state.view = { k: k, x: (r.width - (maxX - minX) * k) / 2 - minX * k, y: (r.height - (maxY - minY) * k) / 2 - minY * k };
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
    ui.side.appendChild(div("side-head", "Changes"));
    if (!(n.marks || []).length) ui.side.appendChild(div("side-row", "none"));
    (n.marks || []).forEach(function (m) {
      ui.side.appendChild(div("side-row", (m.breaking ? "\u26a0 " : "") + m.kind + " " + m.element +
                              (m.detail ? ": " + m.detail : "")));
    });
    ui.side.appendChild(div("side-head", "Impact"));
    if (!(n.impact || []).length) ui.side.appendChild(div("side-row", "none"));
    (n.impact || []).forEach(function (h) {
      ui.side.appendChild(div("side-row", h.name + " (" + h.kind + ") " + h.uses));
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
  function reset(scope) {
    state.selected = null;
    state.scope = scope;
    ui.scope.sel.value = scope;
    relayout();
    renderSide();
    fit();
  }
  function renderBanner() {
    var m = model(), s = m.scope || {};
    clear(ui.banner);
    var text = (s.description || "") + " \u00b7 " + fmt(s.loaded === undefined ? m.nodes.length : s.loaded) +
               " of " + fmt(s.total === undefined ? m.nodes.length : s.total) + " tables loaded \u00b7 showing " +
               fmt(state.ids.length);
    ui.banner.appendChild(div("banner-main", text));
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
    if (state.ids.indexOf(id) < 0) { state.scope = "all"; ui.scope.sel.value = "all"; relayout(); }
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
    reset(L.defaultScope(model()));
  }

  function build() {
    var bar = div("bar");
    bar.appendChild(div("bar-title", diagram.title));
    if (diagram.models.length > 1) {
      var pairs = diagram.models.map(function (m, i) { return [String(i), m.key]; });
      ui.models = picker("Model", pairs, "0", switchModel);
      bar.appendChild(ui.models.wrap);
    }
    ui.scope = picker("Show", SCOPES, state.scope, function (v) { reset(v); });
    ui.layout = picker("Layout", LAYOUTS, state.layout, function (v) { state.layout = v; reset(state.scope); });
    bar.appendChild(ui.scope.wrap);
    bar.appendChild(ui.layout.wrap);
    var fitBtn = make("button", { type: "button" }, "Fit");
    fitBtn.addEventListener("click", fit);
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
    (diagram.notes || []).forEach(function (t) { root.appendChild(div("note", t)); });

    var stage = div("stage");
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
    return box;
  }

  build();
  if (!diagram.models.length) {
    ui.banner.textContent = "No models to show.";
  } else {
    reset(L.defaultScope(model()));
  }
})();
