// A just-enough DOM and fake timers so node can run tools/erd_assets/erd.js (see test_erd_viewer_js.py).
const fs = require("fs");
const path = require("path");

function El(tag) {
  const e = {
    tag, children: [], attrs: {}, listeners: {}, parentNode: null, value: "", scrollTop: 0, _text: "",
    get firstChild() { return this.children[0] || null; },
    get options() { return this.children; },
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; },
    removeChild(c) { this.children.splice(this.children.indexOf(c), 1); c.parentNode = null; return c; },
    insertBefore(c, ref) { c.parentNode = this; this.children.splice(this.children.indexOf(ref), 0, c); return c; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
    addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); },
    removeEventListener(t, f) { this.listeners[t] = (this.listeners[t] || []).filter(x => x !== f); },
    fire(t, ev) { (this.listeners[t] || []).slice().forEach(f => f(Object.assign({ stopPropagation() {}, preventDefault() {} }, ev))); },
    setPointerCapture() {},
    getBoundingClientRect() { return { left: 0, top: 0, width: 800, height: 600 }; },
    set textContent(v) { this.children.forEach(c => { c.parentNode = null; }); this.children = []; this._text = String(v); },
    get textContent() { return this._text + this.children.map(c => c.textContent).join(""); },
  };
  return e;
}

function find(el, pred, out = []) {
  if (pred(el)) out.push(el);
  el.children.forEach(c => find(c, pred, out));
  return out;
}

// Fake timers: nothing runs until advance(ms).
function timers() {
  let now = 0, next = 1, queue = [];
  return {
    setTimeout(fn, ms) { const id = next++; queue.push({ id, at: now + ms, fn }); return id; },
    clearTimeout(id) { queue = queue.filter(t => t.id !== id); },
    advance(ms) {
      const end = now + ms;
      for (;;) {
        const due = queue.filter(t => t.at <= end).sort((a, b) => a.at - b.at)[0];
        if (!due) break;
        queue = queue.filter(t => t !== due);
        now = due.at;
        due.fn();
      }
      now = end;
    },
  };
}

function load(assets) {
  const root = El("div");
  const clock = timers();
  global.document = { getElementById: id => (id === "erd" ? root : null), createElement: El, createElementNS: (ns, t) => El(t) };
  global.window = global;
  global.setTimeout = clock.setTimeout;
  global.clearTimeout = clock.clearTimeout;
  require(path.join(assets, "layout.js"));
  (0, eval)(fs.readFileSync(path.join(assets, "erd.js"), "utf8"));
  return { root, clock, find };
}

module.exports = { load, find };
