# Next: phase 2 of the ERD tool, the local two-panel editor

**Status: phase 2 (the local editor) is built; see `docs/erd-editor.md`. Phase 3 (the AI
chat panel) is not started.** Everything below is the handoff note written at the end of
phase 1, kept as history; where it differs from `docs/erd-editor.md`, that document is right.

Handoff note, written 2026-12-13 at the end of phase 1. Not part of the app's docs.

## Where things stand
Phase 1 (read-only ERD viewer for pull requests) is finished, merged and live.
- App: v0.6.1, `tools/erd_data.py`, `erd_scope.py`, `erd_html.py`, `tools/erd_assets/`
  (`erd.js` renderer, `layout.js` pure functions with node tests). Docs: `docs/erd-viewer.md`.
- Models repo: `.github/workflows/erd-preview.yml` publishes to gh-pages, Pages is enabled,
  `app.pin` is at v0.6.1. Verified end to end on PR #99 (open, preview, close, cleanup).
- Spec and plan for phase 1: `docs/superpowers/specs/2026-12-12-erd-pr-viewer-design.md`,
  `docs/superpowers/plans/2026-12-12-erd-pr-viewer.md`. Phase 2 and 3 are named there as
  later phases; the renderer was built reusable on purpose.

## The vision for phase 2 (from the user)
A dbdiagram.io-like local tool. Left panel: the model (or part of it) pulled from the models
repo, editable: columns, new/deleted tables, relationships, attributes. Right panel (about
3/4 of the screen): a live, read-only diagram that updates as the left panel is edited; the
user can drag, zoom, pick layouts and pan, but not edit on the diagram. The result is the
change the user proposes to the data architects (DAs), via the existing assistant flow that
opens a draft PR. Main users: software developers, data engineers (who do the modeling here)
and the DAs. Phase 3 (later): an AI chat panel that edits the left panel while the user watches.

## Decisions already made that bind phase 2
- Scope control is mandatory: by table name, subject area or whole model (at own risk), with
  the limits 150 (asks to confirm), 1,500 (hard cap), 100 (detail below). Constants in
  `tools/erd_scope.py`. A model can have thousands of tables.
- Same renderer for viewer and editor (`erd.js` and `layout.js`).
- The PR is untrusted data in the viewer; the editor works on the user's own local files.
- Chosen approach was "C": viewer first, then local editor, then chat. Not a DrawDB fork
  (AGPL, GUI-only, no embeddable library).

## Open questions to settle first (brainstorm, do not build yet)
1. How does the editor run: a local web server started by a command (e.g. an extension of
   `python -m tools.erd_html`), or a page that edits files directly? Must work for people
   who only have the assistant and the cloned models repo.
2. What does the left panel edit: the raw YAML text, or a form over the model? How are edits
   validated live (reuse `tools.validate`, `tools.check_parse`, `tools.diff_classify`)?
3. How does an edit become a PR: write the YAML in the working tree and let the existing
   assistant flow commit and open the draft PR, or a button in the editor?
4. Saving layout (positions) is out of scope for the models so far; keep it that way?
5. Which existing mark (added, changed, removed, breaking) shows while editing: compare the
   working copy against `main` live, as phase 1 does for a PR.

## How to start
Use the brainstorming skill, then write the spec, get approval, then the plan, then execute
(the phase 1 process: spec, plan, subagent-driven, separate worktree, whole-branch review).
Reusable pieces: `build_diagram` (diff to Diagram), `render_page`, browse mode of the CLI.
Not yet tested: `erd.js` has no automated DOM test; consider a browser-level test when the
editor makes the page much more interactive.

## Housekeeping left over from phase 1
- Ask a teammate to open a preview link on a real PR (access check).
- Minor deferred items: slow test suite (about 2 minutes), O(n^2) step in `_build_model`,
  selected stub loses its blue outline, root index on Pages lags a minute or two.
- Worktrees that can be removed: `D:\projects\dmc-app-erd`, `D:\projects\dmc-da-erd`,
  `D:\projects\dmc-da-pin` (all merged).
