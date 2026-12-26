# System design as a single-page HTML app

Date: 2026-12-25. Status: draft, awaiting approval.

## Intent

`docs/system-design.md` is the technical description of the whole solution. It will move to a
single self-contained HTML page, `docs/system-design.html`, which becomes the source of truth.
The Markdown file stays in the repository, frozen, and is no longer updated.

The reason: the page will carry interactive explanations (diagrams you can step through, filter
and drill into) that Markdown and Mermaid cannot express, and more of them will be added soon.

**Readers.** People who want to understand the solution and may clone the repository. They are
technical. The page is a design document for them, not a pitch.

## Goals

- Everything in the current Markdown is in the page, with the same section numbers and the same
  anchors (`#7-4-...`), so references such as "section 7.4" stay valid.
- Polished and pleasant to read: sticky table of contents with scroll position, in-page search,
  anchor links on headings, copy buttons on code blocks, light and dark themes, print styles.
- The three Mermaid diagrams become interactive diagrams (first set below).
- A clear extension point so later interactive content is added without touching the rest.
- Works by double-clicking the file: no server, no network, no build step.

## Non-goals and anti-goals

- No marketing tone: no hero banners, taglines, superlatives, animation for its own sake, or
  call-to-action buttons. Plain headings, precise wording, restrained colour.
- No framework, no package manager, no bundler, no external fonts, scripts or CDNs, no analytics.
- Not a replacement for the user guides or the other documents in `docs/`.
- Not publishing on GitHub Pages in this change.
- A failure even if it technically works: an interactive piece that hides information a reader
  needs, or a page that is unreadable without scripts.

## Constraints

- One file. Text, styles, scripts and diagram data are all inside `docs/system-design.html`.
- The repository is Python-only. Verification uses `pytest` and the standard library.
- Text content is plain HTML, readable with scripts disabled. Diagrams and widgets need scripts;
  without them each shows its caption and a short note.
- Accessible: keyboard operable, visible focus, labelled controls, `prefers-reduced-motion` and
  `prefers-color-scheme` honoured, diagrams have text equivalents.
- A change goes through a pull request and `tool-tests`, like any other change in this repository.

## Approaches considered

1. **Plain HTML, inline SVG, vanilla JavaScript (chosen).** One file, diagrams drawn from small
   data blocks. Full control over interaction; nothing to install. Cost: the diagrams are
   redrawn once, and the file is edited by hand.
2. **Same file with Mermaid bundled.** Least rework, but about 2 MB of inlined library and no
   control over interaction beyond what Mermaid offers.
3. **React or Vite built into one file.** Best for large interactive applications, but adds
   Node, a build step and CI changes to a Python-only repository.

## Design

### Page structure

A fixed-width reading column with a left table of contents (collapsible on narrow screens).
Sections 1 to 15 and their subsections keep their numbers and titles. A top bar holds search,
the theme toggle and a link to the frozen Markdown. Footer: version and date, as in the
Markdown status line.

The file is laid out in labelled blocks: styles, content (one `<section>` per numbered
section), data (one `<script type="application/json">` per diagram), scripts (small modules).

### First interactive set

| Where | Interaction |
|---|---|
| 6 Life of a model change | Sequence diagram drawn from data. Step through the seven steps, or click a step in the list to highlight its arrows and dim the rest. Filter by actor. Toggle the notification arrows (Telegram, section 7.4) on and off. The step list and the diagram stay in sync. |
| 3 System context | Components are clickable. A side panel shows what the component is, where it lives and which section describes it. Links to the matching row in the component catalog (section 5). |
| 10.3 ERD editor | The data flow diagram, with the same click-for-detail panel. |
| 5 Component catalog, 7 workflows | Filter and sort the tables. |
| Whole page | Search across sections with highlighted results. Copy buttons on code. Deep links open and highlight the target. |

Every diagram has a data block as its single description, and a plain list of the same facts
below it (the text equivalent).

### Extension point

A widget is a `<div data-widget="name">` with an optional JSON data block. The script keeps a
registry mapping names to render functions. Adding a new interactive piece means one container,
one data block and one registered function, with no change to the page shell.

### Content migration

A one-time conversion produces the HTML from the Markdown (a throwaway script, not committed),
then the result is edited by hand: tables, code blocks and the section numbering are checked
against the Markdown. Wording is kept as is. From then on, only the HTML is edited. The
Markdown receives one line at the top saying it is superseded by `system-design.html`.

### Tests

`tests/test_system_design_page.py`, standard library only (`html.parser`, `json`):

- Every section 1 to 15 exists with a unique id, and subsections 4.1 to 4.7, 7.1 to 7.4, 8.1
  to 8.3, 10.1 to 10.3 and 14.1 to 14.2 exist.
- Every in-page `href="#..."` points at an existing id.
- No `http` source for `script`, `link` or `img` (nothing loaded from the network).
- Every diagram data block is valid JSON, every step refers to a declared participant, and every
  numbered step in section 6 appears in both the data and the list.
- Every widget named in the content is registered in the script.

Behaviour in a browser is checked by hand with the Chrome tools before the pull request, and
the result is noted in the pull request.

## Left to the builder

Visual design details (type, spacing, colours within the restrained style), exact search
implementation, the layout of the side panel, and the order the widgets are built in. The
first set above is the target for this change; further widgets come later.

## Decisions to confirm

These are my calls, not agreed yet:

- File name `docs/system-design.html`; the Markdown is frozen with a one-line note.
- No GitHub Pages for now. Clone readers open the file locally.
- Anchors and section numbers stay exactly as in the Markdown.
- Hand-maintained single file, with no generator.
