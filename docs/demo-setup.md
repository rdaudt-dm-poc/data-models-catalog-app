# Demo setup on another workstation

For Windows and PowerShell. Run commands one line at a time. Do this before the
day of the demo: it has not been tried on a second machine.

The demo uses two repositories. The models repository (`data-models-catalog`) is
what both roles clone. The app repository (`data-models-catalog-app`) holds the
tools, rules and AI skills; the models repository runs it at the exact commit its
`app.pin` names. Step 4 (`scripts/bootstrap`) fetches that app into each clone and
installs the skills, so nothing else has to be installed for them. It needs network
access to PyPI and `download.pytorch.org`.

## You need

| Tool | Check with |
|---|---|
| Git for Windows, with Git Credential Manager | `git --version` and `git credential-manager --version` |
| Python 3.12 (CI uses it; the tests also passed on 3.14) | `python --version` |
| GitHub CLI | `gh --version` |
| Claude Code, signed in | `claude --version` |
| Atlassian MCP server, only to demo requirements retrieval | `claude mcp list` shows `atlassian` (install: `docs/requirements-from-jira.md`) |

You also need to be able to sign in to both GitHub accounts, including any
second factor:

| Account | Role in the demo |
|---|---|
| `rdaudt` | Data architect (DA) |
| `roquedaudt` | Project team |

Prepare two browser windows that stay signed in to different accounts, for
example a normal window for `rdaudt` and a private window or second profile for
`roquedaudt`.

## 1. Tell Git who you are

Needed for the commits the demo script makes.

    git config --global user.name "Your Name"
    git config --global user.email "you@example.com"

## 2. Clone twice

One clone of the models repository per role. The account in the URL tells Git
whose sign-in to use. The paths match the demo script; if you use others, adjust
the script's commands.

    git clone https://rdaudt@github.com/rdaudt-dm-poc/data-models-catalog.git D:\projects\dmc-da
    git clone https://roquedaudt@github.com/rdaudt-dm-poc/data-models-catalog.git D:\projects\dmc-team

The repositories are public, so cloning does not ask you to sign in.

Give each clone its own email, so the co-design marks can tell the two people
apart (the global email above is shared by both clones otherwise):

    git -C D:\projects\dmc-da config user.email <the DA's email>
    git -C D:\projects\dmc-team config user.email <the project team member's email>

Only someone who maintains the app needs a clone of the app repository, and not
for the demo:

    git clone https://github.com/rdaudt-dm-poc/data-models-catalog-app.git D:\projects\dmc-app

## 3. Sign in

Git, once for each account. Each run shows a code: enter it in the browser
window signed in as that account.

    git credential-manager github login --device
    git credential-manager github login --device
    git credential-manager github list

The list should show `rdaudt` and `roquedaudt`.

Use two PowerShell windows, each with its own GitHub CLI configuration.
These are operator setup commands, not steps for the project team member.

**Project team window:**

    cd D:\projects\dmc-team
    $env:GH_CONFIG_DIR = "$env:APPDATA\gh-team"
    $env:DMC_EXPECTED_LOGIN = "roquedaudt"
    Remove-Item Env:GH_TOKEN, Env:GITHUB_TOKEN -ErrorAction SilentlyContinue
    gh auth login --hostname github.com --web --git-protocol https
    gh api user --jq .login

Sign in using the project team browser profile. The result must be `roquedaudt`.
Decline any offer to configure Git authentication through `gh`; retain the
existing Git Credential Manager configuration.

**DA window:**

    cd D:\projects\dmc-da
    $env:GH_CONFIG_DIR = "$env:APPDATA\gh-da"
    $env:DMC_EXPECTED_LOGIN = "rdaudt"
    Remove-Item Env:GH_TOKEN, Env:GITHUB_TOKEN -ErrorAction SilentlyContinue
    gh auth login --hostname github.com --web --git-protocol https
    gh api user --jq .login

Sign in using the DA browser profile. The result must be `rdaudt`.
Again, retain Git Credential Manager for Git operations.

After both logins, repeat `gh api user --jq .login` in both windows to verify
that neither login changed the other. Verify `git remote -v` in each clone:
the HTTPS remote username must match the intended account. Separate CLI
configuration directories isolate session configuration, not OS permissions;
this is a demo setup, not a production security boundary.

**Every subsequent demo session:** repeat the `cd`, environment assignments,
token removal and identity check in each respective window, skipping
`gh auth login` if the expected identity is already active. Launch `claude`
from that window only after verification. Claude inherits these variables.
Do not switch `gh` accounts inside a running Claude session.

## 4. Set up both clones

`scripts\bootstrap.ps1` checks out the app at the commit `app.pin` names into
`.app\`, creates `.venv`, installs the app's requirements (including the CPU build of
PyTorch and the libraries for the duplicate table search, so the first run takes several
minutes) and copies its skills into `.claude\skills\`. None of these are committed. Run it in each clone, and
again whenever `app.pin` changes (the tools warn when `.app\` is out of date):

    cd D:\projects\dmc-da
    .\scripts\bootstrap.ps1

    cd D:\projects\dmc-team
    .\scripts\bootstrap.ps1

## 5. Check the setup

In the DA clone:

    .venv\Scripts\python -m pytest -q tests
    .venv\Scripts\python -m tools.validate HEAD
    git fetch origin
    .venv\Scripts\python -m tools.metrics
    git branch -r --list "origin/seed/*"

Expected: the repository tests (they check the workflow files and the layout)
pass except `test_the_app_is_not_in_this_repository[.claude/skills]`, a known
false alarm: bootstrap put the skills there and Git does not track them. All 128 model files validate (126 tables and views, two manifests), the
metrics print, and nine `seed/` branches are listed. The app's own tests run in the app repository, not here.
The metrics already count earlier test pull requests; the demo script shows how
to leave them out.

Run `claude` in each clone once and accept the question about trusting the
folder.

Sign-in and push rights show only on a push. Check both with a branch you delete
straight away. In each clone:

    git push origin origin/main:refs/heads/setup-check
    git push origin --delete setup-check

Then open the repository's **Activity** page and confirm that the push from the
team clone shows `roquedaudt` and the one from the DA clone shows `rdaudt`. If
both show the same account, fix it before the demo: a DA's approval does not
count on a branch the DA pushed.

## Do not copy or set up

- **The checks app's private key** (`.pem`). GitHub holds it as a secret.
- **An Anthropic API key for the AI review.** It runs on GitHub.
- **SQL Server.** The models are already in the repository.

## If it goes wrong

- Git pushed as the wrong account: `git credential-manager github logout <account>`,
  then sign in again as in step 3.
- `gh` shows the wrong account: stop Claude, check `GH_CONFIG_DIR` and
  token overrides, and authenticate again in that window. Recheck both windows.
- A push has the wrong identity: stop before opening a pull request; fix Git
  credentials and repeat the push identity test on a fresh branch.
- `cherry-pick` asks for an identity: step 1.
- A tool warns that the app is not at the pinned commit: run
  `.\scripts\bootstrap.ps1` again.
- The assistant does not know the modeling rules or the skills: `.app\` is missing.
  Run `.\scripts\bootstrap.ps1`, then start `claude` again.

Optional: [Telegram notifications](demo-notifications.md) for both roles.

Then follow [the demo script](demo-script.md).
