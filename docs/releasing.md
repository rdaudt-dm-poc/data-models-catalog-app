# Changing the app and getting it into the models repository

The app (this repository) is ordinary software. The models repository
(`<org>/<models-repo>`) runs it at the exact commit its `app.pin`
names, so a change here has no effect there until a data architect approves moving
the pin.

## 1. Change the app

1. Branch, change, and run the tests: `.venv/Scripts/python -m pytest -q`.
2. Open a pull request. The `app-main` ruleset needs a pull request and a passing
   `tool-tests`. No approval is required.
3. Merge it.

Say in the pull request when it touches `config/people.yaml` (a fallback; the deployment's own list is `config/project.yaml` in the models repository), `standards/`,
`schema/`, `platforms/` or `tools/`: these change what is enforced or who may decide, and the
pin comment in the models repository will flag them.

## 2. Release

Tag the merged commit and note its full id:

    git switch main && git pull
    git tag -a v0.X.Y -m "what changed"
    git push origin v0.X.Y
    git rev-parse HEAD

## 3. Move the pin

In the models repository, on a branch, edit `app.pin`: set `sha` to the full commit
id and `tag` to the label, then open a pull request. Only `app.pin` should change.

The `pin-review` workflow comments with what the move changes, listing files that
change the rules, the checks or who decides first. A data architect approves it
(or merges through the bypass with a decision).

Until then the models repository keeps running the old app. After the merge, people
working with the assistant run `scripts/bootstrap` again to get the new tools and
skills; the tools warn when `.app/` is not at the pinned commit.

The `erd-preview` workflow in the models repository (see `docs/erd-viewer.md`) runs
the app at the pinned commit, so a pin move also changes what it runs. Mention that in the release note when a release changes
`tools/erd_*`.

Changes to the skills in `authoring/` (for example `co-design`) and to `tools/erd_*`
reach the models repository only with the pin move. After it, people run
`scripts/bootstrap` again to get them.

## Duplicate table detection (one time)

This release changes `standards/` (a new blocking rule) and needs the embedding
library where the review and the assistant run. Order matters:

1. In the models repository, merge the pull request that installs
   `requirements-similar.txt` in `review.yml` and `scripts/bootstrap`. It does
   nothing while the pinned app has no such file, so it is safe to merge first.
2. Then tag here and move `app.pin`.

Moving the pin first would leave every change that adds a table without a review.

## Cutover release (one time: the move to the platform layout)

The models repository moves from `models/<database>/<schema>/<name>.yaml` to
`models/<platform>/<model>/<file>.yaml` with a `model.yaml` per model. This takes two
pull requests in the models repository, in this order, because the `model-schema`
check runs the app that `app.pin` names **on `main`**, and it has no bypass. While
`main` pins the old app, that app rejects every file in the new layout, so a single
pull request that migrates the models and moves the pin can never pass it.

1. Merge the multi-platform work here, tag it, and note the full sha (section 2).
2. Pin pull request. In the models repository, on a branch from `main`, change only
   `app.pin` to the tag and sha from step 1. No model file changes, so the old app
   still validates them and `model-schema` passes. The pull request needs data
   architect approval because it changes what is enforced; `standards` and
   `ai-review` may fail or be unreliable on it, and the `review-gate` bypass covers
   them.
3. Migration pull request, opened after step 2 is merged. On a branch from `main`
   (now pinned to the new app), with the app checkout at that tag, run
   `python -m tools.migrate_layout .` (without `--lineage`: the app's
   `lineage/lineage.json` was already converted to object ids in this release;
   `--lineage` is only for a lineage file still keyed by `Database.Schema.Name`).
   Review the diff: files are renamed and rewritten (`subject_area` and
   `physical.platform` leave the table, `logical.description` becomes `description`)
   and a `model.yaml` is added per model. Nothing else should change. Now the
   checks run the new app, so `model-schema` passes on the new layout.
4. Keep the window between steps 2 and 3 short, and nobody works in the models
   repository meanwhile: after step 2, `main` holds old-layout files under the new
   pin, so any other pull request fails `model-schema` until step 3 is merged, and
   any change made in the old layout must be migrated too.

What to expect on the migration pull request (step 3). The checks run the new app
but read the base side of the diff in the old layout. Checked by reading the code
and running small probes:

- `model-schema` reads only the head, which is in the new layout, and the app is the
  new one, so it passes. If it fails, stop: it has no bypass.
- `standards` (`python -m tools.standards`) fails with `KeyError: 'description'`.
  It also reads the base models, to ignore violations that already existed, and
  rule D-01 reads the top-level `description` that old-layout files do not have (it
  is under `logical`). The check run crashes. This is expected and is not a problem
  with the migration. Were D-01 not to crash, a second effect would appear: the
  base side is treated as platform `<database>` (the folder where the platform now
  is), so rules limited with `platforms: [sqlserver]` are not applied to it, and
  every existing violation of those rules would be reported as new.
- The AI review reaches the same `KeyError` through `new_findings`, unless its size
  check stops it first: every file is renamed, so the change is probably "too large
  for the AI review. A data architect has to review it", which is the graceful
  outcome. Either way, do not rely on the AI review for this pull request.
- `impact`, routing and decisions compare base and head by object id. A pure rename
  yields no changes in a probe, so they are expected to work. This was not verified
  on a real old-layout base.

The data architect therefore reviews the migration pull request by hand: confirm the
diff is renames and `model.yaml` additions only, confirm that `model-schema`
passes, and merge through the `review-gate` bypass with a decision that says the
failing checks are the layout cutover. From the next pull request on, the base is in
the new layout and every check works normally. The app carries no compatibility code
for the old layout; `tools/migrate_layout.py` is the only place that knows it, and
it can be deleted after the cutover.

## Platform in object ids (one time: the id migration)

Object ids now start with `<platform>.<prefix>.` and every `model.yaml` needs a
`prefix`. This follows the same two-pull-request sequence as the cutover above, for
the same reason: `model-schema` runs the app that `app.pin` names on `main` and has
no bypass. The old app's manifest schema rejects `prefix`, so a pull request that
migrates the models cannot pass until `main` pins the new app.

1. Tag the release and note the full sha (section 2).
2. Pin pull request: change only `app.pin`. The models are still in the old format,
   which the old app validates, so `model-schema` passes. A data architect approves it
   (it changes `schema/`, `platforms/` and `standards/`; say so in the pull request).
3. Migration pull request, after step 2 is merged. With the app checkout at the new
   tag, run on a branch from `main`:

       python -m tools.migrate_ids .

   Without `--lineage` and `--exceptions`: this release's `lineage/lineage.json` and
   `standards/exceptions.yaml` in the app are already migrated; those flags are only
   for a lineage or exceptions file still in the old format. The prefix of each model
   is taken from its existing ids (the one first segment they all share), and the tool
   is safe to re-run. If a model's ids mix first segments it refuses and changes
   nothing.
4. Keep the window between steps 2 and 3 short and freeze other work in the models
   repository: after step 2 every other pull request meets old-format files under the
   new app.

What to expect on the migration pull request: `tools/standards.py` keys existing
violations by (rule, element, message), so every id change makes every existing
violation count as new. `impact`, routing and decisions read every object as dropped
and added. The AI review will likely stop as "too large". Do not rely on these checks.
The data architect reviews by hand that the diff only rewrites ids and adds `prefix`
to each `model.yaml`, confirms `model-schema` passes, and merges through the
`review-gate` bypass with a decision that says the failing checks are the id
migration.

This cutover is done. `tools/migrate_ids.py` was deleted afterwards; it is in git
history at the `v0.5.0` tag (`git show v0.5.0:tools/migrate_ids.py`). The app carries no
code that reads the old id format.

## Lineage and extraction

`python -m tools.extract` regenerates the models in the models repository (the
current directory, or `DMC_MODELS_ROOT`) and `lineage/lineage.json` in the app. It
produces two changes: a models pull request (reviewed as usual) and an app pull
request for the lineage, then a pin move to include it. Lineage can lag the models
between extractions.

### Refresh the demo baseline

Re-extract when the databases change, or the extraction rules do (a new standard, a
new subject area, a changed extractor). The extraction runs on Windows only for now:
it reads SQL Server with a Windows login through ODBC Driver 17, and needs
`pip install -r requirements-extract.txt`.

0. No SQL Server with the two databases yet? `scripts\install-adventureworks.ps1 -Server <server>` restores
   `AdventureWorks2019` and `AdventureWorksDW2019` from Microsoft's sample backups. What it
   needs and its options: `docs/install-adventureworks.md`.
1. Look first, without writing: `python -m tools.extract <server> --check` reads the
   databases and prints what would change, including how many foreign keys leave
   their subject area (the target is 0; areas are in `tools/extract/subject_areas.yaml`).
2. Write to a scratch folder: `python -m tools.extract <server> --out <dir>`. Compare it
   with `models/` in the models repository (`diff -r --strip-trailing-cr`), then copy
   what you want. Run `python -m tools.validate HEAD` and `python -m tools.standards
   origin/main HEAD` there. Columns stay `unclassified`: PII tags will come from
   OpenMetadata, not from the extraction.
3. App pull request for `lineage/lineage.json`, release, then a models pull request
   with the new models and the pin move (steps 1 to 3 above). A data architect approves
   it; a finding that cannot be fixed gets a `/decision` with a deferral.
4. After it merges, tag the merge commit in the models repository and push the tag:
   `git tag -a demo-baseline-<date> -m "AdventureWorks, extracted <date>"`. The
   newest `demo-baseline-*` tag is what `scripts/reload-demo` restores. Older
   tags stay; the untagged-date `demo-baseline` holds the obsolete layout.

Using the baseline: anyone starts fresh with `scripts/reload-demo --local` (a local
branch, nothing pushed), and a data architect resets the shared demo with
`scripts/reload-demo --pr` (a pull request). Both are in the models repository.

The databases it reads, and the id prefix of each, are declared in
`tools/extract/databases.yaml`. To extract a new database, add a line there
(`<DatabaseName>: <prefix>`, lower snake_case, not used by another model on the
platform). A bad or duplicated prefix is refused before anything is written. Never
change the prefix of a database already in the models repository: it would change
every id.

## Pull request template

GitHub reads `.github/pull_request_template.md` from the models repository. A copy
is in `authoring/pull_request_template.md` because a test uses it. Change both.
