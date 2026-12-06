# Changing the app and getting it into the models repository

The app (this repository) is ordinary software. The models repository
(`rdaudt-dm-poc/data-models-catalog`) runs it at the exact commit its `app.pin`
names, so a change here has no effect there until a data architect approves moving
the pin.

## 1. Change the app

1. Branch, change, and run the tests: `.venv/Scripts/python -m pytest -q`.
2. Open a pull request. The `app-main` ruleset needs a pull request and a passing
   `tool-tests`. No approval is required.
3. Merge it.

Say in the pull request when it touches `config/people.yaml`, `standards/`,
`schema/` or `tools/`: these change what is enforced or who may decide, and the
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

## Lineage and extraction

`python -m tools.extract` regenerates the models in the models repository (the
current directory, or `DMC_MODELS_ROOT`) and `lineage/lineage.json` in the app. It
produces two changes: a models pull request (reviewed as usual) and an app pull
request for the lineage, then a pin move to include it. Lineage can lag the models
between extractions.

## Pull request template

GitHub reads `.github/pull_request_template.md` from the models repository. A copy
is in `authoring/pull_request_template.md` because a test uses it. Change both.
