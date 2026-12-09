# Adding a platform

A platform is a place the models are written for (SQL Server today). Each one is a
folder under `platforms/` in this repository. Adding one is an app change, so it goes
through a pull request here and then a pin move in the models repository. Say in the
pull request that it touches `platforms/`: it changes what a model file may contain.

## The files

    platforms/<id>/
      platform.yaml   who it is and how its files are named
      schema.json     what a model file on this platform may contain
      guidance.md     what the modeling assistant and the AI reviewer need to know

The folder name is the platform id and `platform.yaml` must repeat it as `id`;
loading fails otherwise. The id is also the folder under `models/` in the models
repository: `models/<id>/<model>/<file>.yaml`.

### platform.yaml

| Field | Meaning |
|---|---|
| `id` | Equals the folder name. Used in `models/<id>/`, in rule `platforms` lists and by `python -m tools.platforms` |
| `name` | The human name, for example `SQL Server` |
| `aliases` | Other words people use for it (`mssql`, `tsql`). Optional |
| `namespace` | An ordered list of the `physical` fields that group objects on this platform: `[]` (none), `[schema]` (SQL Server) or `[catalog, schema]`. Optional, default `[]`. A scalar (`namespace: schema`) is rejected. It is recorded for the platform's schema and guidance; no check reads it today |
| `file_stem` | A Python format string over the object's `physical` block. The file must be named `<stem>.yaml`. Default `{name}` |

`file_stem` is used by the model-schema check: it formats `file_stem` with the
object's `physical` fields and requires the file name to match, so SQL Server's
`"{schema}.{name}"` makes `Sales.Customer` live in `Sales.Customer.yaml` and lets
`Sales.Address` and `Person.Address` sit side by side in one model folder. Every
field the stem names must exist in `physical`, or the check reports that the file
name cannot be built. The extractor does not read `file_stem`: it writes the
SQL Server pattern directly (`tools/extract/build.py`), so a new platform's extractor
must build the same names itself.

Example (`platforms/sqlserver/platform.yaml`):

    id: sqlserver
    name: SQL Server
    aliases: [sql server, sqlserver, mssql, tsql]
    namespace: [schema]
    file_stem: "{schema}.{name}"

### Object ids

Ids are `<platform>.<prefix>.<namespace parts>.<object>`, for example
`sqlserver.aw2019.sales.sales_order_header`. The platform is the folder id; the
prefix is the `prefix` in the model's `model.yaml` (required); the namespace parts
follow the platform's `namespace` (none, one or two). Relationships are
`<platform>.<prefix>.rel.<table>__<target>`. The validator requires every id to start
with `<platform>.<prefix>.`; the rest of the shape, including how many namespace
parts, is set by the `id` pattern in the platform's `schema.json`. Ids are not derived
from or checked against physical names, so a rename keeps its id.

### schema.json

A JSON Schema (draft 2020-12) for one model file on this platform. Model files are
validated against the schema of the platform folder they sit in. Copy
`platforms/sqlserver/schema.json` and change `physical` and the types. Two things
are shared across platforms and kept in the schema: every object has an `id`, a
`kind`, a top-level `description` and an `owner`, and every attribute an `id` and a
`description`. Object ids are global; models do not reference each other.

The tools read these fields on every platform, so the schema must require them:
`id`, `kind` (`table` or `view`), `description`, `owner`, `physical.name`,
`attributes` (a list, possibly empty), and on each attribute `id`, `description`,
`classification`, `physical.name`, `physical.type` and `physical.nullable`.
`keys`, `indexes`, `relationships` and `depends_on` are optional for the tools. Other
`physical` fields are free: apart from `service`, they are joined in file order to
say where an object lives (SQL Server: `database.schema.name`), so changing one is
reported as a rename of the object.

### guidance.md

Plain description of the platform for the assistant and the reviewer: where objects
live, how types behave, what is idiomatic. Do not restate rules here; rules are only
in `standards/rules.yaml`. Read it with `python -m tools.platforms guidance <id>`.

## Aliases and resolving a name

`python -m tools.platforms resolve "<text>"` answers which platforms a sentence
names. A platform matches when its id, name or an alias appears in the text as a
whole word (case ignored). When some matched platform matched through a term that no
other platform has (an exclusive term), only those platforms are returned. When
every match is through shared terms, all matches are returned and the assistant asks
which one is meant. So give each platform at least one alias or name that is its
own, and expect a shared alias (two platforms both listing `acme`) to produce a
question rather than a guess. `python -m tools.platforms list` lists the ids.

## Rules and platforms

A rule in `standards/rules.yaml` applies on every platform unless it says otherwise.
Example (`platform_params` is not used by any rule in `standards/rules.yaml` yet):

    - id: T-01
      platforms: [sqlserver]        # only these platforms
      params: {types: [text, ntext, image]}
      platform_params:              # optional per-platform overrides of params
        sqlserver: {types: [text, ntext, image]}

- `platforms` limits a rule to the listed ids. No `platforms` means all platforms.
  The checks and the AI review both honour it.
- `platform_params` maps a platform id to values laid over the rule's `params` for
  that platform only.
- After editing the rules, regenerate the documentation:
  `python -m tools.rules_md`.

A new platform therefore starts with the platform-neutral rules (naming, keys,
descriptions, classification). Add `platforms: [<id>]` rules or `platform_params` for
anything specific to it, and check that existing rules limited to `sqlserver` are
not needed on the new platform.

## Testing

`tests/fixtures/platforms/` holds small made-up platforms used only by tests:
`acme-one` and `acme-two` (which share the aliases `acme`) and `docdb` (no aliases,
an empty schema). They exist so tests can prove behaviour such as shared-alias
resolution without shipping a second real platform. Load them with
`load_platforms(Path("tests/fixtures/platforms"))` and pass the result where a
registry is accepted (for example `model_errors(files, platforms)`).

For a real new platform:

1. Create the three files and run `.venv/Scripts/python -m pytest -q`; the
   registry test and the validation tests load every folder under `platforms/`.
2. Add a model for it under `tests/fixtures/models/<id>/<model>/` including a
   `model.yaml`, and a test that `model_errors` accepts it.
3. Run `python -m tools.platforms resolve "<its name>"` and confirm it returns
   the id.
