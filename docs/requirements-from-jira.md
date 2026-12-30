# Requirements from Jira and Confluence

The assistant can bring a PRD, its Jira epics and their stories into your clone, so
you can model from them. The skill is `retrieve-requirements`. It only reads from
Atlassian; it never creates, edits or comments on anything in Jira or Confluence.

## One-time setup: the Atlassian MCP server

The skill talks to Atlassian through the Atlassian MCP server (a connector for Claude
Code). Install it once per person and workstation:

    claude mcp add --transport http --scope user atlassian https://mcp.atlassian.com/v2/mcp

`--scope user` makes it available in every project on your machine, so both the DA
and the team clone use it. Then sign in:

1. Start `claude` in your clone and type `/mcp`.
2. Select `atlassian` and choose to authenticate. A browser window opens; sign in to
   your Atlassian account and allow access.
3. Check that `/mcp` shows `atlassian` as connected.

You see only what your own Atlassian account can see. The assistant never uses
anyone else's sign-in.

The skill reaches the clone with the app: it needs `app.pin` at v0.19.0 or later, and
`scripts/bootstrap` run again after the pin moves. Restart Claude afterwards.

## Using it

Say what you want, in business words, for example:

> Retrieve the requirements for aw-ride.
> Get the requirements for epic KAN-82.
> Refresh the requirements from the PRD "AwRide subscription".

You can give an epic key, a Jira label or a PRD page. The assistant always retrieves
the **whole PRD**, because entities in one epic depend on rules in others. If you name
one epic of several, it recommends retrieving them all and asks.

When it finishes it tells you the folder, how many epics, requirements and stories it
retrieved, the PRD version, and findings that need a decision (for example a story that
disagrees with the PRD, or a requirement no story covers). It does not start modeling.

To model from them, point the assistant at the folder:

> Use the requirements in requirements/aw-ride and propose the model.

Anything you want done differently, such as ignoring an epic or treating a story as
out of scope, you tell the assistant in the conversation. Do not edit the retrieved
files by hand: a refresh replaces them.

## What it writes

    requirements/<project>/
      index.md              scope, epics, findings
      prd.md                the full PRD, one heading per requirement
      epics/<EPIC-KEY>.md   one file per epic, with its stories
      epics/no-epic.md      stories with the set's label but no epic, if any

- The text is copied word for word. Nothing is summarised or corrected; problems
  are reported as findings, not resolved.
- `<project>` is the name you give, else the label the epics share (such as `aw-ride`).
- Running it again for the same project replaces these files.

## `requirements/` is never committed

The retrieved text is private source material and the models repository is public.
`requirements/` is listed in `.gitignore` of the models repository, and the assistant
never adds it to a commit or a pull request. If `git status` ever shows `requirements/`
as untracked in your clone, the ignore line is missing: add `requirements/` to `.gitignore`
and tell a data architect.

## Limits

- Images, diagrams, attachments, comments, child pages and embedded macros are not
  retrieved. The index lists them as "Not retrieved".
- Only epics and their direct stories are read, not sub-tasks.
- The copy is made by the assistant, so it checks a few items against the source
  before reporting. It is still worth reading `index.md` before you rely on it.

## If it goes wrong

| You see | Do |
|---|---|
| The assistant says the Atlassian server is missing or not signed in | Run the install command above, or `/mcp` and authenticate again |
| It cannot find the PRD from the epics | It asks you for the PRD page name or address; give it |
| It finds epics linking to different PRD pages | Tell it which page you mean |
| The skill is not offered | Check `app.pin`, run `scripts/bootstrap`, restart Claude |
