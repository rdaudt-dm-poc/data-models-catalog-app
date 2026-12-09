# Interactive end-to-end test: project team and data architect

A manual walkthrough where one person plays two roles in turn.

| Role | GitHub account | Folder | PowerShell window | Browser |
|---|---|---|---|---|
| Project team member | `roquedaudt` | `D:\projects\dmc-team` | **Team window** | **Edge** |
| Data architect (DA) | `rdaudt` | `D:\projects\dmc-da` | **DA window** | **Chrome** |

The team member talks only to the AI data modeling assistant (Claude) in the Team
window. The DA works in the DA window and in Chrome on GitHub.

Every command block below starts with a **Run in:** line. It says one of three things:

- **Team window** or **DA window**: type it in that window and no other.
- **Both windows**: type the same lines in the Team window, then again in the DA window.
- **Any window**: it does not matter which window you use. Type it once.

Commands are for PowerShell. Type them one line at a time. What the assistant says can
differ from what is written here: "Expected" is what the design and the local checks
predict, not a guarantee.

## Read this first

- **Do not use the seeded scenarios yet.** The `seed/s01` to `seed/s09` branches and the
  `git cherry-pick origin/seed/...` commands in `docs/demo-script.md` are still in the
  old layout (`models/<Database>/<Schema>/...`). Use only the live prompts below until
  the seeds are re-cut.
- **Do not use the demo script's reset recipe.** Its `demo-baseline` tag holds the old
  layout, so it would undo the migration. Use the reset in section 6.
- `rdaudt` is a member of the `data-architects` team, which the code-owner review
  requires.
- This guide covers setup, then two rounds: a clean additive change (round 1) and a
  breaking rename (round 2).

## 1. One-time setup

### Step 1. Sign in to GitHub in each browser

- In **Edge**, sign in to https://github.com as `roquedaudt`.
- In **Chrome**, sign in to https://github.com as `rdaudt`.

Check each one: click the avatar at the top right of any github.com page. It says
"Signed in as ...". Every time this guide says "enter the code", you enter it in the
browser of the account being signed in: Edge for `roquedaudt`, Chrome for `rdaudt`.
Before you authorize, GitHub names the account it is authorizing. If it is the wrong
one, do not authorize.

### Step 2. Open two PowerShell windows

Open two separate PowerShell windows and keep both open for the whole test. Call the
first the **Team window** and the second the **DA window**. They are independent: a
setting typed in one does not exist in the other.

### Step 3. Clone the repository, one folder per role

Run in: **Any window**. It does not matter which one. The account in the URL picks the
sign-in. Both folders may already exist and be empty.

    git clone https://rdaudt@github.com/rdaudt-dm-poc/data-models-catalog.git D:\projects\dmc-da
    git clone https://roquedaudt@github.com/rdaudt-dm-poc/data-models-catalog.git D:\projects\dmc-team

### Step 4. Sign in to Git, once per account

This guide signs in to GitHub twice per account, with two different tools. Step 4 is
Git Credential Manager (used by `git push` and `git pull`). Step 5 is the GitHub CLI
`gh` (used for pull requests and the identity check). Each keeps its own login and
cannot use the other's, so you enter a code four times in total.

Run in: **Any window**. Run it once. Git Credential Manager stores the logins in
Windows, shared by every window.

    git credential-manager github login --device --no-ui --username rdaudt

It prints a code and a web address. Open https://github.com/login/device in **Chrome**,
enter the code and authorize. Then:

    git credential-manager github login --device --no-ui --username roquedaudt

Open https://github.com/login/device in **Edge**, enter the code and authorize. Then:

    git credential-manager github list

The list should show `rdaudt` and `roquedaudt`. If an account already has a credential,
its login can finish without showing a code; add `--force` to sign in again.

### Step 5. Sign in to the GitHub CLI, once per window

Each window has its own GitHub CLI login, kept in its own folder through `GH_CONFIG_DIR`.

Run in: **Team window**

    cd D:\projects\dmc-team
    $env:GH_CONFIG_DIR = "$env:APPDATA\gh-team"
    $env:DMC_EXPECTED_LOGIN = "roquedaudt"
    Remove-Item Env:GH_TOKEN, Env:GITHUB_TOKEN -ErrorAction SilentlyContinue
    gh auth login --hostname github.com --web --git-protocol https

Answer the prompts like this:

1. "Authenticate Git with your GitHub credentials?" Answer `n`. Git Credential Manager
   already handles Git. This question is not the sign-in.
2. It prints a one-time code and "Press Enter to open https://github.com/login/device".
   Open https://github.com/login/device in **Edge**, enter the code and authorize. The
   browser then says "Congratulations, you're all set!".
3. Go back to the terminal and **press Enter**. `gh` does not check for the
   authorization until you do, even though you already authorized it. Enter also opens
   a tab in your default browser, which may not be Edge. Ignore it and close it.
4. Wait for `Logged in as roquedaudt` in the terminal. If the code expires (about 15
   minutes), press Ctrl+C and run the `gh auth login` line again.

Then check the identity. It must print `roquedaudt`:

    gh api user --jq .login

Run in: **DA window**

    cd D:\projects\dmc-da
    $env:GH_CONFIG_DIR = "$env:APPDATA\gh-da"
    $env:DMC_EXPECTED_LOGIN = "rdaudt"
    Remove-Item Env:GH_TOKEN, Env:GITHUB_TOKEN -ErrorAction SilentlyContinue
    gh auth login --hostname github.com --web --git-protocol https

Answer the same prompts, with `n` to the first one. Enter the code in **Chrome**, then
press Enter in the terminal.
Then check the identity. It must print `rdaudt`:

    gh api user --jq .login

### Start-of-session lines (every new window, after the first time)

Whenever you open a new PowerShell window, repeat the first four lines of its block in
step 5 (`cd`, the two `$env:` lines and the `Remove-Item` line), and the identity check.
Skip `gh auth login`: the login is already saved. Launch `claude` from a window only
after its identity check passes, and never switch accounts inside a running Claude
session. If a window prints the wrong account, close it and open a new one.

### Step 6. Bootstrap both clones

Run in: **Both windows**. Each window runs it in its own folder.

    .\scripts\bootstrap.ps1

Do not activate a virtual environment first. The script creates `.venv` itself, and
every later command in this guide calls `.venv\Scripts\python` by name, so you never
activate it. If your prompt starts with `(something)`, another environment is active:
run `deactivate` before the script.

Expected last line: `Ready: the app at fc8586bef639, skills installed in .claude/skills.`
That is app v0.5.0, the commit `app.pin` names. The script needs `python` on your PATH,
and takes a minute or so the first time (it clones the app and installs packages).

### Step 7. Check that each clone pushes as its own account

Run in: **Both windows**

    git push origin origin/main:refs/heads/setup-check
    git push origin --delete setup-check

Then, in either browser, open the **Activity** page of the models repository
(`rdaudt-dm-poc/data-models-catalog`, not the app repository):
https://github.com/rdaudt-dm-poc/data-models-catalog/activity

The push from the
Team window must show `roquedaudt` and the one from the DA window `rdaudt`. If both
show the same account, fix it before going on: a DA's approval does not count on a
branch the DA pushed.

### Step 8. Check the DA clone

Run in: **DA window**

    .venv\Scripts\python -m pytest -q tests
    .venv\Scripts\python -m tools.validate HEAD

Expected: `57 passed, 1 failed`. The one failure is
`test_the_app_is_not_in_this_repository[.claude/skills]`, and it is a known false alarm.
The test looks at the folder on disk, and bootstrap (step 6) put the skills there. Git
tracks none of them (`.claude/skills/` is in `.gitignore`). Ignore it and run the
`validate` line.

### Step 9. Let Claude trust each folder

Run in: **Both windows**

    claude

Accept the question about trusting the folder, then exit Claude.

## 2. The two changes

| Round | Change | What it exercises |
|---|---|---|
| 1, clean | Record the promotion code on sales orders | The assistant asking for the platform, an edit in the new layout, an additive change, review and merge |
| 2, breaking | Rename `Person.MiddleName` to `MiddleInitial` | The impact report, the I-01 justification rule, a DA decision |

Both were tried locally against the migrated repository. Round 1 gave a safe, additive
change with `model-schema` and `standards` passing. Round 2 gave `change:breaking`, with
I-01 blocking until a `Justification:` line is in the description, and an impact report
listing nine real views plus synthetic consumers.

## 3. Round 1: the promotion code

### Part A. Team window

Run in: **Team window**. Start Claude:

    claude

Then say this to Claude. It does not name the platform on purpose, so you can see the
assistant ask.

> We need to record the promotion code a customer entered when placing a sales order.

- **Expected:** it cannot tell the platform and asks which one. Answer `SQL Server`.
  It should then say the platform is `sqlserver` and read that platform's guidance.
- **Business questions:** answer with these demo assumptions: one optional promotion
  code per order, text up to 50 characters, not personal information, owned by the
  sales team. Agree to the proposed design before it edits anything.

Then say:

> Please show me the proposed change, any downstream impact, and whether it meets our modelling standards. Do not submit it yet.

- **Expected:** a local `model/...` branch, one new column in
  `Sales.SalesOrderHeader.yaml`, `model-schema` and `standards` passing,
  `change:additive`, impact "safe". Nothing is pushed yet.

Then say:

> Prepare this change for review by the data architecture team.

When it explains publishing to the public repository, say:

> Yes, submit this change for review.

- **Expected:** `open-model-pr` checks the GitHub identity against `DMC_EXPECTED_LOGIN`,
  pushes, and opens a draft pull request as `roquedaudt`. It reports the pull request
  number. Write it down.

### Part B. DA, in Chrome and the DA window

1. In **Chrome**, open the pull request. Check the author is `roquedaudt`.
2. Wait one to two minutes for the checks: `model-schema`, `standards`, `impact`,
   `ai-review`. The draft should turn ready and ask `data-architects` for review.
3. Read the impact report and the AI review comment. The AI review advises only; it
   cannot approve.
4. In **Chrome**, approve:
   1. Open the **Files changed** tab.
   2. Click the green **Submit review** button (it has a dropdown arrow) in the bar
      above the file list. GitHub's older pages called it **Review changes**.
   3. In the box that opens, select the **Approve** radio button (typing "Approve" in
      the text box is not enough: the review would be recorded as a plain comment and
      the merge stays blocked). Then click **Submit review** again. No `/decision`
      comment is needed for a normal approval.
5. Still in **Chrome**, merge: go to the **Conversation** tab, scroll to the bottom, click
   **Merge pull request**, then **Confirm merge**.
   - If the pull request is still a draft, wait for the checks to turn it ready.
   - If the merge button is greyed out, wait for the four checks to finish.
   - If it waits for a code-owner review, check that Chrome is signed in as `rdaudt`
     (a `data-architects` member). The author, `roquedaudt`, cannot approve.
6. Run in: **DA window**

        git pull
        git fetch origin
        .venv\Scripts\python -m tools.metrics

### Part C. Optional follow-up, Team window

Run in: **Team window**, in a Claude session. Ask Claude: "What is the status of my
proposed change? Explain any findings and what I need to do next."

## 4. Round 2: the breaking rename

### Part A. Team window

Run in: **Team window**. Pull `main` first, then start a fresh Claude session:

    git switch main
    git pull
    claude

Say:

> The MiddleName column on Person holds only an initial in practice. Please rename it to MiddleInitial.

- **Expected:** the platform is read from the existing model. After the edit, the
  assistant follows the `impact-preview` skill: I-01 blocks, and the impact report lists
  nine views and the synthetic consumers.
- **Your answer:** give a justification and ask for the dependent views to be updated:

> The column only ever holds an initial. Please update the dependent views, and note the warehouse load will be changed by the BI team.

Whether the assistant really updates the views is a result to watch, not a promise. The
`Justification:` line is what clears I-01 either way.

Then say "Prepare this change for review by the data architecture team." and "Yes,
submit this change for review." as in round 1.

### Part B. DA, in Chrome and the DA window

- **Expected:** `standards` and `ai-review` green once the `Justification:` line is in
  the description.
- In **Chrome**: read the impact report, approve, merge.
- Run in: **DA window**

        git pull
        .venv\Scripts\python -m tools.metrics

### Optional: the DA rejects

To test a rejection, in **Chrome** choose **Request changes**, then comment (the verb
alone on the first line):

    /decision reject
    missed: K-02 models/sqlserver/AdventureWorks2019/Sales.SalesOrderHeader.yaml:12 - <what the AI missed>
    reason: <why>

Wait for the checks app to answer **Recorded** before closing the pull request. The
`missed:` line needs a real rule, file and line.

## 5. What to look at

| Check | Where | Pass means |
|---|---|---|
| Platform asking | Team window, round 1 | It asks, and states `sqlserver` after your answer |
| New-layout edit | The pull request files, in Chrome | One file under `models/sqlserver/AdventureWorks2019/`, no schema folders |
| Preview | Team window | `model-schema` and `standards` pass; change classes as expected |
| Identity | Pull request author and Activity page | `roquedaudt` for the team push, `rdaudt` for the DA |
| Checks | Pull request, in Chrome | `model-schema`, `standards`, `impact`, `ai-review` run on the pinned app |
| Impact | Round 2 pull request, in Chrome | Nine real views, synthetic consumers, I-01 cleared by the justification |
| Metrics | DA window | The counts include both pull requests |

## 6. Reset afterwards

Both rounds change `main`. In the DA clone, reset the models to the migration merge
(`e97435e`, the platform-prefixed ids).

Run in: **DA window**

    git fetch origin
    git switch -c demo/reset-run1 origin/main
    git rm -r -q models
    git checkout e97435e -- models
    git commit -m "Reset models after the test run"
    git push -u origin HEAD
    gh pr create --base main --title "Reset models after the test run" --body "Justification: removes the test changes."

Then in **Chrome**, comment `/decision self-merge` with a reason (and a line per
finding, if the reply asks), and merge through the bypass. Delete only the `model/` and
`demo/` branches you created.

## 7. Not yet seen running

- The draft-to-ready routing after the migration.
- The AI review comment on a real pull request (only its prompt was built locally).
- The assistant following the `model-change` and `impact-preview` skills interactively.
  Treat its wording as a result, not a script.

If a step goes wrong, note what you see before changing anything.
