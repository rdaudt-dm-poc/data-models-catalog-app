# Platform in object ids, and a declared prefix per model

Size: small change. Status: awaiting approval (revised: namespace depth is per platform; ids are start-with checked only).

## Intent

Ids are already globally unique (`tools/validate.py` keeps one id map across all
models). The format does not say who owns an id, so a future cross-model
reference could not resolve an id to its model without a convention. Make every
id carry its platform and its model's prefix, and make the prefix a declared,
enforced property of the model. The goal is a foundation for cross-model
references later.

## Goals

- Id format: `<platform>.<prefix>.<namespace parts>.<object>` for objects, object
  id + `.<column>` for columns, `<platform>.<prefix>.rel.<table>__<target>[__<column>]`
  for relationships. The platform decides how many namespace parts there are:
  `sqlserver.aw2019.person.address` (schema), `mongodb.shop.orders` (none),
  `databricks.sales.silver.orders` (catalog and schema). A schema is not assumed.
- `model.yaml` gains a required `prefix` (snake_case). Manifest schema updated.
- Validator: every id in a model starts with `<platform>.<prefix>.`, where
  platform is the folder and prefix is the manifest's; no two models share a
  platform and prefix. Ids are not derived from or compared with the physical
  names: an id stays a stable identity, and a rename keeps it (as the
  model-change skill says today).
- `platform.yaml` `namespace` changes from an optional string to an ordered list
  of `physical` fields, possibly empty (`[]`, `[schema]`, `[catalog, schema]`).
  Documented in `docs/adding-a-platform.md`; still not read by a check. Each
  platform's `schema.json` id pattern sets its own namespace depth, replacing the
  fixed "two or more segments" pattern.
- Extraction takes the prefix from the manifest or a parameter, not a hard-coded
  dict only (`tools/extract/build.py` `PREFIXES` stays as the default for the two
  sample databases).
- Rewrite the ids in fixtures, `lineage/lineage.json`,
  `tools/extract/synthetic_lineage.json`, `standards/exceptions.yaml`, tests, docs
  and `authoring/skills/model-change/SKILL.md`.

## Non-goals

- Cross-model references. The validator still rejects a reference into another
  model; lifting that is a later change.
- Opaque or generated ids.
- Deriving ids from physical names, or checking them against them.
- Adding a second platform; only SQL Server exists, so migration handles it alone.

## Constraints and consequences

- Changes `schema/`, `platforms/` and `standards/` (exceptions are keyed by id),
  so the pull request must say it changes what the checks enforce.
- The models repository holds the real ids. After this is released it needs a
  one-off rewrite of ids and manifests and a pin move; until then, a diff would
  read every object as dropped and added. Provide a migration script
  (`tools/migrate_ids.py`, same style as `tools/migrate_layout.py`) that rewrites
  ids, manifests, lineage and exceptions in a models checkout.

## Approaches considered

- A. Platform segment only: smallest, but leaves prefix ownership unenforced.
- **B. Platform segment plus declared, enforced prefix (chosen).** An id names
  its owning model, so a later cross-model reference resolves from the id alone.
- C. Opaque ids: unreadable in diffs and PR review, which rely on readable ids.

## Left to the builder

- Prefix field name and pattern details in the manifest schema.
- Whether the migration script also handles `lineage` and `exceptions`, or the
  tools do it on load (prefer the script; no dual-format support).
- Order of the work and test layout.
