# System design HTML page Implementation Plan

**Status (checked 2026-12-27):** Built (v0.11.0). Checkboxes below were not ticked during the work.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace `docs/system-design.md` as the source of truth with one self-contained page, `docs/system-design.html`, with the same content and a first set of interactive diagrams and tables.

**Architecture:** One hand-maintained HTML file: styles, content (one `<section>` per numbered section), JSON data blocks, and small vanilla-JS modules. A widget registry maps `data-widget` names to render functions, so later interactive pieces need no change to the shell. A standard-library pytest file checks structure and data.

**Tech Stack:** HTML, CSS, vanilla JavaScript, inline SVG; pytest with `html.parser` and `json`.

**Spec:** `docs/superpowers/specs/2026-12-25-system-design-html-design.md`

## Global Constraints

- One file, `docs/system-design.html`. No network: no `http(s)` in `src` of `script`, `link`, `img`; no CDN, font or analytics.
- No build step, no framework, no new Python dependency. Tests use the standard library only.
- Section ids: `s1` to `s15`; subsections `s4-1`, `s7-4`, and so on (dots become dashes). Section numbers and titles are the Markdown's, unchanged.
- Wording is carried over from `docs/system-design.md` as it stands (section 6 uses "Project team member", "Local AI assistant", "GitHub Actions (AI-powered)", the seven named steps).
- Plain, technical tone: no hero banner, tagline, superlative, call-to-action or decorative animation.
- Text content readable with scripts off; each widget container holds a `<noscript>` note and a text equivalent list.
- Keyboard operable, visible focus, labelled controls; honour `prefers-color-scheme` and `prefers-reduced-motion`.
- Commit trailer: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Commit, push and PR only when the user asks.
- Working branch: `docs/system-design-html`.

## Review Focus

- A heading id that changes between the Markdown and the page breaks "section 7.4" style references: test every id.
- A widget whose data names a participant, node or step that does not exist renders a broken diagram silently: test the cross-references.
- Text in data blocks (`<`, `&`, quotes, `</script>`) must be drawn as text, never as markup: the widgets set `textContent`, and a test feeds `</script><b>x` through the data validator's escape rules.
- Search or filter with no match, or an empty query, must show a clear empty state, not a blank page.
- Opening a deep link (`#s7-4`) with a hash that matches nothing must leave the page usable.

---

## File structure

| File | Responsibility |
|---|---|
| `docs/system-design.html` | The page (content, styles, data blocks, scripts) |
| `tests/test_system_design_page.py` | Structure and data tests |
| `docs/system-design.md` | Frozen; gains a one-line superseded note (Task 7) |

Conversion of the Markdown to a first HTML draft uses a throwaway script in the scratchpad, never committed.

---

### Task 1: Content migration and structure tests

**Files:**
- Create: `docs/system-design.html`, `tests/test_system_design_page.py`

**Interfaces:**
- Produces (used by every later task): test helper `load_page() -> PageInfo` in the test file, with `ids: set[str]`, `hrefs: list[str]` (in-page `#...` targets), `external_refs: list[str]` (any `src`/`href` on `script`/`link`/`img` that starts with `http`), `json_blocks: dict[str, object]` (id → parsed JSON of `<script type="application/json">`), `widgets: list[str]` (values of `data-widget`).
- Produces: the page contains `<section id="sN">` for N in 1..15 and `<section id="sN-M">` for subsections 4.1–4.7, 7.1–7.4, 8.1–8.3, 10.1–10.3, 14.1–14.2; a `<nav id="toc">` placeholder; a `<main id="content">`.

- [ ] **Step 1: Write the failing tests** in `tests/test_system_design_page.py`:
  - `test_all_sections_present`: every id above exists and each is unique (count equals set size).
  - `test_internal_links_resolve`: every `#id` in `hrefs` is in `ids`.
  - `test_no_network_references`: `external_refs == []`.
  - `test_headings_match_markdown_titles`: for every `##` and `###` heading in `docs/system-design.md` (until frozen, it is the reference), the page has a heading element with the same number and title text.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_system_design_page.py -q`. Expected: FAIL (file missing).
- [ ] **Step 3: Create `docs/system-design.html`.** Generate a first draft from the Markdown with a scratchpad script (pip `markdown` with the tables extension installed with `--target` in the scratchpad), wrap it in the page frame (head with `<meta charset>`, viewport, title "Data models catalog: system design"; `<nav id="toc">`; `<main id="content">`), give each section and subsection its id, then hand-check tables, code blocks and the section 15 glossary against the Markdown. Replace each of the three Mermaid blocks with `<div data-widget="NAME"></div>` plus `<noscript>` and a text-equivalent list: `sequence` (section 6), `flow-context` (section 3), `flow-erd-editor` (section 10.3). Add minimal readable CSS (system font stack, 72ch column, tables, code).
- [ ] **Step 4: Run the tests.** Expected: PASS. Open the file in a browser and read through it.
- [ ] **Step 5: Commit** `docs/system-design.html tests/test_system_design_page.py` with message `docs: system design page, content migrated`.

### Task 2: Page shell (TOC, anchors, copy, theme, print)

**Files:**
- Modify: `docs/system-design.html`, `tests/test_system_design_page.py`

**Interfaces:**
- Consumes: Task 1 ids and `PageInfo`.
- Produces: JS namespace `window.SD = { widgets: {}, register(name, fn), }` where `fn(el, data)` renders into `el`; the shell calls `register`ed functions for every `[data-widget]`, passing the parsed JSON of the block named by `data-source` (or `null`).

- [ ] **Step 1: Write the failing test** `test_toc_lists_every_section`: the script-built TOC is data-free, so the test instead asserts that every `<section>` heading has an `id` and an `<a class="anchor" href="#id">` link, and that `SD.register` is defined in the script text.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement** in the page: TOC built at load from the `h2`/`h3` elements (nested list in `#toc`, sticky, collapsible under 900 px, current section marked by `IntersectionObserver` with `aria-current`); an anchor link appended to each heading; a copy button on each `pre`; a theme toggle (light, dark, system, stored in `localStorage`, default from `prefers-color-scheme`); print CSS (TOC hidden, links not decorated); `SD` registry and widget bootstrap; unknown hash on load leaves the page at the top without error.
- [ ] **Step 4: Run the test.** Expected: PASS. Check in the browser: TOC follows scrolling, theme persists, copy works, `#nonsense` does not break.
- [ ] **Step 5: Commit** `docs: system design page shell`.

### Task 3: Search

**Files:**
- Modify: `docs/system-design.html`, `tests/test_system_design_page.py`

**Interfaces:**
- Produces: search box `#search` in the top bar and results list `#search-results`; function `SD.search(query: string) -> Array<{id: string, title: string, snippet: string}>` (case-insensitive substring over section text, one result per section/subsection, in document order, empty array for an empty or blank query).

- [ ] **Step 1: Write the failing test** `test_search_control_present`: `#search`, `#search-results` exist and the script defines `SD.search`. (Behaviour is checked in the browser.)
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement** the search: results panel under the box with the section number and title and a snippet with the match marked using `<mark>` created through DOM nodes, never `innerHTML`; Enter or click jumps to the section; `Esc` clears; "No results" text for no match; `/` focuses the box.
- [ ] **Step 4: Run the test.** Expected: PASS. In the browser: `app.pin` finds sections 3 and 8; `zzzz` shows "No results"; empty box shows nothing.
- [ ] **Step 5: Commit** `docs: system design page search`.

### Task 4: Sequence widget (section 6)

**Files:**
- Modify: `docs/system-design.html`, `tests/test_system_design_page.py`

**Interfaces:**
- Consumes: `SD.register`.
- Produces: data block `<script type="application/json" id="data-life-of-change">` with this shape:
  `{"participants":[{"id":"U","label":"Project team member"}, ...], "steps":[{"n":1,"title":"Draft","anchor":"s6-step-1"}, ...], "messages":[{"step":1,"from":"U","to":"A","text":"describes a need","kind":"call"|"result"|"notification"}, ...]}`; widget `sequence` registered with `SD.register('sequence', render)`.
- Participants, steps and messages are the section 6 diagram's: six participants (U, A, W, G, C, D), seven steps, every message of the current Mermaid diagram with its step, and `kind` `notification` for the arrows labelled "notification:".

- [ ] **Step 1: Write the failing tests:**
  - `test_life_of_change_data_valid`: the block parses; every message `from`/`to` is a participant id; every `step` is in `steps`; steps are numbered 1..7 consecutively; every step has at least one message; every `anchor` exists in `ids`.
  - `test_section6_list_matches_steps`: the seven list items in section 6 each carry the id given by a step `anchor`.
  - `test_data_text_is_inert`: a helper `safe_json_for_script(obj) -> str` (defined in the test as the documented rule: `<`, `>`, `&` escaped to `\u003c` and so on) applied to a string containing `</script><b>x` yields a string with no `<` character; assert the page's data blocks themselves contain no `</` sequence.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Add the data block and a `<ol>` whose items have ids `s6-step-N`. The widget draws an SVG (participants across the top, lifelines, arrows in message order, solid for `call`, dashed for `result` and `notification`) using `createElementNS` and `textContent`. Controls above the diagram: Previous, Next, a "Show all" reset, a checkbox per participant (hide its lifelines and the messages touching it), and a "Notifications" checkbox. The current step is highlighted in the diagram and in the list; clicking a list item selects the step; other messages are dimmed (opacity, not removed). Keyboard: left and right arrows move the step when the widget has focus. A text equivalent list sits under the diagram (collapsed `details`).
- [ ] **Step 4: Run the tests.** Expected: PASS. In the browser: step through all seven; hide the Data architect; toggle notifications; check light and dark; check `prefers-reduced-motion` (no transitions).
- [ ] **Step 5: Commit** `docs: system design page, interactive life-of-a-change diagram`.

### Task 5: Flow widget with detail panel (sections 3 and 10.3)

**Files:**
- Modify: `docs/system-design.html`, `tests/test_system_design_page.py`

**Interfaces:**
- Consumes: `SD.register`, ids from Task 1.
- Produces: widget `flow` registered once, used by `flow-context` and `flow-erd-editor` (the `data-widget` value is `flow`; the instance is chosen by `data-source`); data shape:
  `{"groups":[{"id","label","x","y","w","h"}], "nodes":[{"id","label","group","x","y","detail","section"}], "edges":[{"from","to","label"}]}` where `section` is an id from `ids` and coordinates are in SVG units.
- Data blocks `data-context` (nodes of the section 3 flowchart, groups "User's machine" and "GitHub") and `data-erd-editor` (nodes of the section 10.3 flowchart).

- [ ] **Step 1: Write the failing tests:** `test_flow_data_valid` for both blocks: unique node ids; edges reference existing nodes; each node's `group` (if set) exists; each `section` is in `ids`; every node has a non-empty `detail`.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement** the widget: SVG boxes and arrows with arrow heads and edge labels; clicking or pressing Enter on a node selects it and fills a side panel (`label`, `detail` as text, a "See section N" link to the node's section); the selected node's edges are emphasised and others dimmed; Escape clears. Convert the current diagram contents to the two data blocks, keeping the same labels. Add the text-equivalent edge list.
- [ ] **Step 4: Run the test.** Expected: PASS. In the browser: select every node in both diagrams; links jump to the right section.
- [ ] **Step 5: Commit** `docs: system design page, clickable system and ERD editor diagrams`.

### Task 6: Table filter and sort

**Files:**
- Modify: `docs/system-design.html`, `tests/test_system_design_page.py`

**Interfaces:**
- Produces: any `<table data-filterable>` gets a filter box and sortable headers (click a `th` to sort, a second click reverses, `aria-sort` set); applied to the section 5 component catalog, the workflows table in section 7, the routes table in section 10.3 and the glossary in section 15.

- [ ] **Step 1: Write the failing test** `test_filterable_tables_marked`: the four tables carry `data-filterable`, each has a `thead`.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement** the enhancement in the shell script: filter by substring over the row text, "No matching rows" row when nothing matches, filter cleared by Escape; sorting is stable and text-based (case-insensitive).
- [ ] **Step 4: Run the test.** Expected: PASS. In the browser: filter `erd` in section 5; sort the glossary; filter `zzzz`.
- [ ] **Step 5: Commit** `docs: system design page, filterable tables`.

### Task 7: Freeze the Markdown, verify, hand over

**Files:**
- Modify: `docs/system-design.md` (first line only), `README.md` and any document that links to `docs/system-design.md` (found with grep), `tests/test_system_design_page.py`

- [ ] **Step 1: Write the failing test** `test_markdown_is_marked_superseded`: the first non-empty line of `docs/system-design.md` names `system-design.html`. Change `test_headings_match_markdown_titles` to read the frozen Markdown unchanged (it stays valid because the Markdown no longer changes).
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Add** one line at the top of the Markdown: `> Superseded by [system-design.html](system-design.html), which is now the source of truth. This file is kept for reference and is no longer updated.` Point README and other links at the HTML page, keeping the Markdown link where a GitHub-readable copy is wanted.
- [ ] **Step 4: Verify.** Run the full suite (`CI=1 .venv/Scripts/python -m pytest -q`): expected all pass. Then in Chrome (tools loaded via `ToolSearch`): open the file, check the console is clean, check TOC, search, the section 6 stepper, both flow diagrams, table filters, light and dark, a 600 px wide window, and print preview. Record what was checked.
- [ ] **Step 5: Commit** `docs: freeze the Markdown system design, link the page`. Ask the user before pushing or opening the PR; the PR body notes that `docs/` only is touched and lists the browser checks.
