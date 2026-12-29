---
name: model-change
description: Use when someone wants to add, change, drop or rename a table, view, column, key or relationship in the data models, including when they describe a business need rather than a design.
---

# Drafting a model change

Turn what the person needs into edits to the YAML under `models/`.

## 1. Find the platform

Everything depends on the platform, so settle it first.

- Existing model: read the platform from its `model.yaml`.
- New request: run `python -m tools.platforms resolve "<what the person said>"`.
  With one match, say which platform it is and continue. With zero or several
  matches, ask which platform they mean, in plain words. "Databricks" alone is
  not enough: it can be the lakehouse or the lakebase, so ask which.
- Then read `python -m tools.platforms guidance <id>` for that platform and follow it.

## 2. Understand the need

Read `standards/rules.yaml` and `standards/exceptions.yaml` first, then the
models of the subject area and any object close to the request. Extending an
existing object is often better than adding one, and neighbouring models show the
types and keys to match.

Before designing a new table, look for tables of the same model that already hold
the concept:

    python -m tools.similar --model models/<platform>/<Model> --name <Name> --description "<what one row is>" --columns <A,B,C>

It lists the closest tables. They are candidates, not verdicts: read them, tell
the person what already exists, and prefer extending a table over adding one. If
a new table is still right although one holds the same concept, put a line in the
pull request description that starts `Justification: <new table name>`, followed
by the person's own reason. If the command says the search did not run, say so
instead of saying that nothing similar exists.

Ask about whatever you cannot read from the models or the request, one question
at a time, offering your best proposal as the default:

- For a new table: what does one row mean? Which model does it belong to?
- What identifies a row?
- What does it connect to, and how many of each side?
- For each column: what it means, its type, and whether it can be empty.
- Does any column hold personal or sensitive information?
- Who owns it?

Do not invent business meaning. A description you cannot support is worse than a
question.

For structural changes the person wants to see or edit on a diagram (several
tables, relationships, a subject area), offer the ERD editor and, if they want
it, continue with the `erd-editor` skill. It is optional: working only with you
stays fine.

Then show the proposed design as a short table in plain words and get agreement
before editing.

## 3. Edit the files

First get onto a branch for this change, before touching a file: run
`git fetch origin`, then `git switch -c model/<short-topic> origin/main`. If you
are already on a `model/` branch for this request, stay on it. If there are
uncommitted changes you did not make, ask before switching.

One file per object: `models/<platform>/<Model>/<stem>.yaml`. There are no
schema folders. Copy the field order of a neighbouring file. The platform's
schema under `platforms/` defines what is allowed.

Read the file again before you change it or describe it (`python -m tools.model_show
<table>`): the person may have edited it since you last looked.

Subject areas are groups of tables, and they are edited only in the model's
`model.yaml`. Every table id listed there must exist, and a table may be in no
area, one or several. A model with only physical tables is fine where the
platform's schema allows it. For a new table, ask which subject area it belongs
in and put it there. If the person does not know, leave it out and say so in the
pull request: the review warns the data architect, who may assign one.

IDs are how a change is recognised, so:

| Element | ID |
|---|---|
| Object | `<platform>.<prefix>.<namespace parts>.<object>` |
| Column | object ID + `.<column>` |
| Relationship | `<platform>.<prefix>.rel.<table>__<target table>`, plus `__<column>` if two point at the same table |

All parts in snake_case. A new model's `model.yaml` must declare a `prefix`
(lower snake_case, not used by another model on the same platform). Take the platform and the prefix from the model's
`model.yaml`; the namespace parts (for SQL Server, the schema) follow the
platform's guidance. For example, column `PromoCode` of `Sales.SalesOrderHeader`
is `sqlserver.aw2019.sales.sales_order_header.promo_code`.

- **Rename:** change the names, keep the ID. A new ID reads as a drop and an add.
- **Drop:** remove the attribute and every key, index and relationship that
  names it.
- Keys and indexes list physical column names. A relationship maps this object's
  column to the column of the target object.
- `classification`: never add it. The schema rejects it: classification is kept in the data catalog, not in model files.
- A view keeps its `sql` and `depends_on` true to each other. Editing a model
  file does not change any database.

## 4. Check

Run `python -m tools.preview` with the repository's virtual environment (see
`CLAUDE.md`). Fix what you can and run it again. For each finding left, tell the
person what it means in plain words, quoting the rule from `standards/rules.yaml`.
Do not bend a name or a description just to silence a check: if the rule seems
wrong for this case, say so, so the DA can decide.

If the change drops, renames, narrows or tightens anything, continue with the
`impact-preview` skill. Otherwise offer `model-review`, then `open-model-pr`.
