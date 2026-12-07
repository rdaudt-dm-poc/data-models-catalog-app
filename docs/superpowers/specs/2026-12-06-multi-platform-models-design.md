# Multi-platform models, subject areas, no schema folders: design

Status: decisions agreed in conversation 2026-12-06; the written doc is pending the user's review.
Approach chosen: **A** (platform layer first, one-time cutover to the new layout, migration script for the models repo).

## Intent
The catalog assumes one platform (SQL Server) and one layout. It must support many data
platforms/technologies, group tables into subject areas, and stop encoding database
schemas as folders. Governance is unchanged.

## Goals
1. **Platform/technology as a first-class unit** (R1). `databricks-lakehouse` and
   `databricks-lakebase` are separate platforms; "Databricks" is only an alias matching both.
   A platform has 0..n models; a model belongs to exactly one platform.
2. **Fully separate canonical schema per platform.** No shared core, no inheritance
   (revisit only when a second real case appears).
3. **Rules stay in one `standards/rules.yaml`.** Each rule declares `platforms:` (default: all) and
   may carry per-platform params. `RULES.md` stays one generated view.
4. **Subject areas** (R2): a named list of tables within a model; a table may be in 0..n.
   Declared only in the model manifest. Rules and governance never see them.
5. **No schema folders** (R3). Where a platform has the concept (under whatever name), it is
   a field in that platform's canonical table schema.
6. **AI is platform-aware.** The modeling assistant resolves the platform from the existing
   model, or from aliases in the request; it asks when absent or ambiguous. The AI reviewer
   (CI, cannot ask) takes the platform from the PR's model manifest; a missing/unknown
   platform is a blocking deterministic failure.
7. **Physical-only models** are allowed. Logical-to-physical mapping is 1-to-1, so an object and an
   attribute each carry one `description` (and one `classification`) shared by both views; `logical`
   keeps only an optional name. Description rules apply to every model; only the logical-name rule
   needs a logical part.

## Non-goals
- Codified logical-to-physical mapping rules (future; data architects own them; the AI will use
  them). Design must not block it: keep `logical` and `physical` as separate blocks.
- Per-platform governance.
- OpenMetadata integration: enrichment is fetched from OMD at physical level later and never stored in model files (to be designed separately).
- Cross-model or cross-platform references (not supported for now).
- Platform inheritance.

## Anti-goals
- Compatibility code carrying the old layout (approach B rejected).
- Any rule read from memory instead of `rules.yaml`.

## Constraints
- Object ids stay globally unique opaque strings. SQL Server ids keep their schema segment;
  the file is flat `Schema.Table.yaml` (schema is a field and a filename prefix, not a folder).
- The models repo runs this app at the commit named by `app.pin`; cutover = one app release
  + one models-repo migration PR that moves the pin, approved by a data architect.
- Changes to `standards/`, `schema/`, `lineage/`, `config/people.yaml` must be called out in the PR.

## Layout (proposal)
```
app:    platforms/<platform-id>/{platform.yaml, schema.json, guidance.md}
models: models/<platform-id>/<ModelName>/model.yaml   # platform, subject_areas: {Name: [tables]}
                                         <Table>.yaml  # flat
```
`platform.yaml`: display name, aliases, and how the platform names its namespace concept
(if any), including the file-name convention.

## Approaches considered
- **A (chosen):** one cutover; cleanest, no legacy code; one big models-repo PR.
- **B:** dual-layout transition; lowers models-repo risk, doubles tool/test paths.
- **C:** slice by requirement; R3 and R1 rewrite the same schema/identity code twice.

## Left to the builder
Platform-neutral identity in `impact`, `diff_classify`, `erd`, `lineage`; migration script and
fixtures; extractor output; skill/CLAUDE.md rewrites; the exact fields of each platform schema
beyond SQL Server (start with SQL Server, plus minimal schemas for the other named platforms).
