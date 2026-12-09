---
name: start-session
description: Use when the person asks to start a data modeling work session, or begins a session and wants to be brought up to date.
---

# Starting a work session

Bring the person up to date and tidy up. Use plain words: say "your change", not
"branch", and "up to date", not "fast-forward". The status report only reads;
the sync and any deletion are the only things that change anything. Follow the
identity rule in `CLAUDE.md`: never switch accounts.

## 1. Look first

Run `python -m tools.session_status`. It prints JSON and changes nothing.

- `errors` has `not_signed_in` or `identity_mismatch`: explain it in plain words,
  make no remote read or write, and stop.
- `tree.dirty` is true or `tree.unpushed` is not empty: the person has work that
  is not saved remotely. Say what it is and ask what to do. Never discard it;
  stash only if they agree.
- `github_unreachable`: carry on with the local steps and say that the request
  list could not be read.

## 2. Bring `main` up to date

Note `app_pin`, then run `git fetch --prune`, `git switch main` and
`git pull --ff-only`. If the pull cannot fast-forward, stop and explain; do not
merge or reset.

If `app_pin` changed, the tools and guidance you loaded are out of date. Run
`scripts/bootstrap`, then tell the person to restart Claude so the new version is
in use, and stop.

## 3. Report

Run the helper again and summarize:

- **Open requests** (`open_prs`): for each, in one line, the checks (`ci`), the
  review state (`review`), and whether it is behind `main` or in conflict.
- **Recent decisions** (`recent_prs`): what was merged or closed, and when.
- **For a data architect only**: `review_requests`, the requests waiting for them.

## 4. Offer cleanup

For each entry in `merged_branches`, say which change it was ("Your change '<title>'
was merged on <date>"). An entry with reason `in_main` has no request: say its work is already part of the
main version. Offer to delete them one by one or all at once, and wait
for the answer.

Delete with `git branch -d <branch>`. If Git refuses because the change was
squash-merged, check that the request really is merged
(`gh pr view <number> --json state`), ask again, and only then use
`git branch -D <branch>`. Never delete a branch with unpushed work or an open request.

## 5. Next

End with: "Resume one of these, or start something new?" Resuming means switching
to that change's branch (`git switch <branch>`). Starting new goes to `model-change`.
