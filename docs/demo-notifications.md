# Demo notifications through Telegram

For the demo on a single workstation only. One Telegram account, one bot and two
groups stand in for the inboxes of the data architect (DA) and the project team
member. Two workflows in the models repository, `notify-pr.yml` and
`notify-review.yml`, send the messages. They change nothing about who reviews,
approves or merges.

## What is sent

| When | Group |
|---|---|
| The team member opens a pull request | DA inbox |
| The AI review passes, so the change is waiting for the DA | DA inbox and Member inbox |
| The AI review finds the change not compliant | DA inbox and Member inbox |
| The DA approves, requests changes or reviews with a comment | Member inbox |
| The DA comments on the pull request (`/decision` comments are not sent) | Member inbox |
| The DA merges | Member inbox |
| The team member pushes new commits | DA inbox |
| The team member comments or reviews (`/decision` comments and bot comments are not sent) | DA inbox |
| The team member closes the pull request without merging | DA inbox |

Pull requests opened by the DA account send nothing, except the AI review messages. The demo has
a single DA account; its GitHub login is written in the workflows (step 4).

Telegram only shows messages and links: nobody types in it. To see what happened
while the DA was away, the DA asks the modeling assistant to catch them up (skill
`recent-activity`), or names a window such as "last 2 days" or "since Monday". By
default the log starts at the DA's last look.

## Set up once

1. In Telegram, send `/newbot` to BotFather and copy the token. Use a bot made for
   this demo: a bot that another program already reads, such as the Claude Code
   Telegram plugin, would compete with step 3.
2. Create two groups, **DA inbox** and **Member inbox**, add the bot to both, and
   send `/start@<bot username>` in each.
3. Get the two chat IDs (group IDs are negative numbers). In PowerShell:

        (Invoke-RestMethod "https://api.telegram.org/bot<TOKEN>/getUpdates").result.message.chat | Select-Object title, id -Unique

4. Tell the workflows who the DA is. The DA's GitHub login is written in the `if:`
   conditions of `notify-pr.yml` and `notify-review.yml` in the models repository.
   Replace it with the login of your DA, through a pull request like any other change.
5. Add the three secrets to the models repository, signed in as an account that may
   manage its secrets. `<org>` is the GitHub organization that owns the models
   repository. Each command asks for the value:

        gh secret set TELEGRAM_BOT_TOKEN -R <org>/data-models-catalog
        gh secret set CHAT_DA -R <org>/data-models-catalog
        gh secret set CHAT_MEMBER -R <org>/data-models-catalog

6. In Telegram Desktop, right-click each group and open it in its own window:
   Member inbox next to the team window, DA inbox next to the DA window.

## If no message arrives

Open the **Actions** tab of the models repository and look at the `notify-pr` or
`notify-review` run. A failed send shows Telegram's error. If `notify-pr` never
runs, the organization's Actions event policy may be blocking
`pull_request_target` for it (see [foundations results](foundations-results.md)).
