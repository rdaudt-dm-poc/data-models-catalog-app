// Pure layout and filtering functions. No DOM, so node can test them.
// Nodes are {id, w, h}; edges are {from, to}. Every function returns {id: {x, y, w, h}}.
(function (root) {
  "use strict";
  var GAP_MAIN = 90, GAP_CROSS = 36, MAX_PER_SLOT = 12, BLOCK_GAP = 90, WRAP_AT = 2600;

  // Ids come from an untrusted PR: every id-keyed table has no prototype ("__proto__", "toString").
  function dict() { return Object.create(null); }

  function size(n) {
    return { w: n.w > 0 ? n.w : 180, h: n.h > 0 ? n.h : 80 };
  }

  // Keep each edge once, drop self-references, unknown ends and the back edges of cycles.
  function acyclicEdges(ids, edges) {
    var known = dict(), adj = dict(), seen = dict(), i;
    ids.forEach(function (id) { known[id] = true; adj[id] = []; });
    for (i = 0; i < edges.length; i++) {
      var f = edges[i].from, t = edges[i].to, key = f + "\u0000" + t;
      if (f === t || !known[f] || !known[t] || seen[key]) continue;
      seen[key] = true;
      adj[f].push(t);
    }
    var color = dict(), kept = [];
    ids.forEach(function (start) {
      if (color[start]) return;
      var stack = [[start, 0]];
      color[start] = 1;
      while (stack.length) {
        var top = stack[stack.length - 1], u = top[0];
        if (top[1] < adj[u].length) {
          var v = adj[u][top[1]++];
          if (color[v] === 1) continue; // back edge: ignored for ranking
          kept.push([u, v]);
          if (!color[v]) { color[v] = 1; stack.push([v, 0]); }
        } else {
          color[u] = 2;
          stack.pop();
        }
      }
    });
    return kept;
  }

  // Longest-path ranks over the acyclic edges (Kahn's algorithm).
  function rankNodes(ids, kept) {
    var rank = dict(), indeg = dict(), out = dict(), queue = [], head = 0;
    ids.forEach(function (id) { rank[id] = 0; indeg[id] = 0; out[id] = []; });
    kept.forEach(function (e) { out[e[0]].push(e[1]); indeg[e[1]]++; });
    ids.forEach(function (id) { if (!indeg[id]) queue.push(id); });
    while (head < queue.length) {
      var u = queue[head++];
      out[u].forEach(function (v) {
        if (rank[u] + 1 > rank[v]) rank[v] = rank[u] + 1;
        if (--indeg[v] === 0) queue.push(v);
      });
    }
    return rank;
  }

  function layered(nodes, edges, direction) {
    var lr = direction !== "TB", ids = nodes.map(function (n) { return n.id; });
    var byId = dict(), result = dict();
    nodes.forEach(function (n) { byId[n.id] = n; });
    if (!ids.length) return result;
    var kept = acyclicEdges(ids, edges || []), rank = rankNodes(ids, kept);
    var preds = dict(), maxRank = 0;
    ids.forEach(function (id) { preds[id] = []; if (rank[id] > maxRank) maxRank = rank[id]; });
    kept.forEach(function (e) { preds[e[1]].push(e[0]); });
    var ranks = [], r;
    for (r = 0; r <= maxRank; r++) ranks.push([]);
    ids.forEach(function (id) { ranks[rank[id]].push(id); });
    // One downward sweep: order each rank by the mean order of its predecessors.
    var order = dict();
    ranks[0].forEach(function (id, i) { order[id] = i; });
    for (r = 1; r <= maxRank; r++) {
      var keyed = ranks[r].map(function (id, i) {
        var p = preds[id], sum = 0;
        p.forEach(function (q) { sum += order[q]; });
        return { id: id, k: p.length ? sum / p.length : i, i: i };
      });
      keyed.sort(function (a, b) { return a.k - b.k || a.i - b.i; });
      ranks[r] = keyed.map(function (e, i) { order[e.id] = i; return e.id; });
    }
    var main = 0;
    ranks.forEach(function (members) {
      for (var s = 0; s < members.length; s += MAX_PER_SLOT) {
        var slot = members.slice(s, s + MAX_PER_SLOT), thick = 0, cross = 0;
        slot.forEach(function (id) {
          var d = size(byId[id]);
          if ((lr ? d.w : d.h) > thick) thick = lr ? d.w : d.h;
        });
        slot.forEach(function (id) {
          var d = size(byId[id]);
          result[id] = lr ? { x: main, y: cross, w: d.w, h: d.h } : { x: cross, y: main, w: d.w, h: d.h };
          cross += (lr ? d.h : d.w) + GAP_CROSS;
        });
        main += thick + GAP_MAIN;
      }
    });
    return result;
  }

  // Lay nodes in rows inside a block; returns {positions, w, h} relative to the block origin.
  function gridBlock(list) {
    var cols = Math.max(1, Math.ceil(Math.sqrt(list.length))), cellW = 0, rowsH = [], pos = dict();
    list.forEach(function (n) { var d = size(n); if (d.w > cellW) cellW = d.w; });
    list.forEach(function (n, i) {
      var row = Math.floor(i / cols), d = size(n);
      if (!rowsH[row] || d.h > rowsH[row]) rowsH[row] = d.h;
    });
    var rowY = [], y = 0;
    rowsH.forEach(function (h, i) { rowY[i] = y; y += h + GAP_CROSS; });
    list.forEach(function (n, i) {
      var d = size(n);
      pos[n.id] = { x: (i % cols) * (cellW + GAP_CROSS), y: rowY[Math.floor(i / cols)], w: d.w, h: d.h };
    });
    return { positions: pos, w: cols * (cellW + GAP_CROSS), h: y };
  }

  function grid(nodes) {
    return gridBlock(nodes).positions;
  }

  function byArea(nodes, areas) {
    var byId = dict(), placed = dict(), groups = [], result = dict();
    nodes.forEach(function (n) { byId[n.id] = n; });
    Object.keys(areas || {}).forEach(function (name) {
      var list = [];
      (areas[name] || []).forEach(function (id) {
        if (byId[id] && !placed[id]) { placed[id] = true; list.push(byId[id]); }
      });
      if (list.length) groups.push(list);
    });
    var rest = nodes.filter(function (n) { return !placed[n.id]; });
    if (rest.length) groups.push(rest);
    var x = 0, y = 0, rowH = 0;
    groups.forEach(function (list) {
      var block = gridBlock(list);
      if (x > 0 && x + block.w > WRAP_AT) { x = 0; y += rowH + BLOCK_GAP; rowH = 0; }
      Object.keys(block.positions).forEach(function (id) {
        var p = block.positions[id];
        result[id] = { x: p.x + x, y: p.y + y, w: p.w, h: p.h };
      });
      x += block.w + BLOCK_GAP;
      if (block.h > rowH) rowH = block.h;
    });
    return result;
  }

  // After a re-layout: a node the user placed (present in `old`) keeps its x,y with the new
  // size; every other node takes the fresh layout. Ids no longer in `nodes` are dropped.
  function mergePositions(old, nodes, layoutResult) {
    var out = dict();
    (nodes || []).forEach(function (n) {
      var o = old && old[n.id], fresh = layoutResult && layoutResult[n.id];
      if (o && Number.isFinite(o.x) && Number.isFinite(o.y)) out[n.id] = { x: o.x, y: o.y, w: n.w, h: n.h };
      else if (fresh) out[n.id] = { x: fresh.x, y: fresh.y, w: fresh.w, h: fresh.h };
    });
    return out;
  }

  // Which scope to start in: "with neighbours", or everything when nothing changed.
  function defaultScope(model) {
    return model.changed && model.changed.length ? "neighbours" : "all";
  }

  // Ids of the nodes to draw, in the model's order. scope: changed | neighbours | all.
  // "neighbours" is the model's own default set (changed + 1 hop, computed once in the data).
  function visible(model, scope) {
    var nodes = model.nodes || [];
    if (scope === "all") return nodes.map(function (n) { return n.id; });
    var keep = dict();
    (scope === "changed" || !model.default ? model.changed || [] : model.default).forEach(function (id) { keep[id] = true; });
    return nodes.filter(function (n) { return keep[n.id]; }).map(function (n) { return n.id; });
  }

  // Search names in the full index; entries without columns in the page are "not loaded".
  function search(model, query) {
    var q = String(query || "").trim().toLowerCase(), loaded = dict(), out = [];
    if (!q) return out;
    (model.nodes || []).forEach(function (n) { if (n.kind !== "stub") loaded[n.id] = true; });
    (model.index || []).forEach(function (e) {
      if (String(e.name).toLowerCase().indexOf(q) >= 0) {
        out.push({ id: e.id, name: e.name, area: e.area, loaded: !!loaded[e.id] });
      }
    });
    return out.slice(0, 50);
  }

  // Which scope choices have something to show: with no changes only "all" does.
  function scopeOptions(model) {
    var any = !!(model.changed && model.changed.length);
    return { changed: any, neighbours: any, all: true };
  }

  function fmt(n) { return Number.isFinite(n) ? n.toLocaleString("en-US") : "?"; }

  // Banner: loaded tables exclude stubs; stubs are drawn as outlines for tables outside the scope.
  function bannerText(model, ids) {
    var s = model.scope || {}, nodes = model.nodes || [], kind = dict(), stubs = 0;
    nodes.forEach(function (n) { kind[n.id] = n.kind; });
    ids.forEach(function (id) { if (kind[id] === "stub") stubs++; });
    var loaded = s.loaded === undefined ? nodes.length : s.loaded;
    var total = s.total === undefined ? nodes.length : s.total;
    var text = (s.description || "") + " \u00b7 " + fmt(loaded) + " of " + fmt(total) +
               " tables loaded \u00b7 showing " + fmt(ids.length);
    if (stubs) text += " (" + fmt(stubs) + " shown only as outlines)";
    return text.replace(/^ \u00b7 /, "");
  }

  // Class names come only from these fixed maps, never from the data.
  var STATUS_CLASS = { added: "s-added", changed: "s-changed", renamed: "s-renamed",
                       removed: "s-removed", unchanged: "s-unchanged" };
  function statusClass(status) {
    return Object.prototype.hasOwnProperty.call(STATUS_CLASS, status) ? STATUS_CLASS[status] : "s-unchanged";
  }
  function nodeClass(node, selected) {
    return "node " + statusClass(node.status) + (node.kind === "stub" ? " stub" : "") + (selected ? " selected" : "");
  }

  function impactText(hit) {
    return hit.name + " (" + hit.kind + "): " +
           (hit.uses === true ? "uses this column" : "downstream, not known to use it");
  }

  // First view of a diagram. Fit everything when that is still readable; otherwise
  // zoom to a readable scale and centre on the changes (or the top-left corner when
  // nothing changed); `exact` fits everything at any scale. `size` is {w, h}; boxes are {x, y, w, h}. Returns {x, y, k}.
  var READABLE_K = 0.6, PAD = 20;
  function bounds(boxes) {
    var b = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity };
    boxes.forEach(function (p) {
      b.x0 = Math.min(b.x0, p.x); b.y0 = Math.min(b.y0, p.y);
      b.x1 = Math.max(b.x1, p.x + p.w); b.y1 = Math.max(b.y1, p.y + p.h);
    });
    return b;
  }
  function viewFor(size, boxes, focus, exact) {
    if (!boxes.length || !(size.w > 0) || !(size.h > 0)) return { x: PAD, y: PAD, k: 1 };
    var all = bounds(boxes), bw = all.x1 - all.x0, bh = all.y1 - all.y0;
    var k = Math.min(1, (size.w - 2 * PAD) / bw, (size.h - 2 * PAD) / bh);
    if (k >= READABLE_K || exact) {
      return { k: k, x: (size.w - bw * k) / 2 - all.x0 * k, y: (size.h - bh * k) / 2 - all.y0 * k };
    }
    if (!focus || !focus.length) return { k: READABLE_K, x: PAD - all.x0 * READABLE_K, y: PAD - all.y0 * READABLE_K };
    var f = bounds(focus), fw = f.x1 - f.x0, fh = f.y1 - f.y0;
    k = Math.max(READABLE_K, Math.min(1, (size.w - 2 * PAD) / fw, (size.h - 2 * PAD) / fh));
    return { k: k, x: (size.w - fw * k) / 2 - f.x0 * k, y: (size.h - fh * k) / 2 - f.y0 * k };
  }

  var api = { viewFor: viewFor, scopeOptions: scopeOptions, bannerText: bannerText, nodeClass: nodeClass,
              statusClass: statusClass, impactText: impactText, layered: layered, grid: grid, byArea: byArea, visible: visible,
              defaultScope: defaultScope, search: search, mergePositions: mergePositions };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.ErdLayout = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
