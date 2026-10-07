---
name: jira-issue-lifecycle
description: >
  Get, create, edit, comment, transition, worklog, and link Jira issues through
  the Atlassian MCP. OPEN after jira-mcp-usage when filing a ticket, updating
  fields, changing status, adding a comment, logging time, or linking issues.
  SKIP for search-only tasks. Confirm writes with the user before calling
  create/edit/transition unless they already ordered that exact write.
---

# Jira Issue Lifecycle

Open `jira-mcp-usage` first. Unknown project / type / required fields / assignee
→ open `jira-project-metadata` and resolve them **before** create. Default
`cloudId`: `https://opentrons.atlassian.net`.

**Write gate:** if the user asked to search, triage, or "draft a ticket", show
the plan and wait. If they said "create/update/transition this", call the tool.

## Get

```text
getJiraIssue(
  cloudId="https://opentrons.atlassian.net",
  issueIdOrKey="PROJ-123"
)
```

Default fields are enough for status/assignee/description. Need comments →
`fields: ["summary", "status", "comment", ...]`. Need custom fields →
`fields: ["*all"]`. `editJiraIssue` returns the same default field set; re-get
with `*all` if you still need extras.

ARI from Rovo (`ari:cloud:jira:…:issue/…`) → `fetch(id=ari)`, not `getJiraIssue`.

## Create

Order: types → required fields → (optional) accountId → `createJiraIssue`.

```text
createJiraIssue(
  cloudId="https://opentrons.atlassian.net",
  projectKey="PROJ",
  issueTypeName="Bug",          # exact name from metadata
  summary="[Component] Error type — brief symptom",
  description="## Issue\n...\n## Steps\n1. ...",
  assignee_account_id="<from lookupJiraAccountId>",
  additional_fields={
    "priority": {"name": "Medium"},
    "labels": ["abr"]
  }
)
```

- Subtask: `parent` = parent key; type must be a subtask type.
- Epic children: create the Epic first, then pass `parent` = epic key (or the
  project's epic-link custom field in `additional_fields` if `parent` is
  rejected).
- Priority, labels, components, fixVersions, `customfield_*`: **only** via
  `additional_fields`.
- Optional `transition: { "id": "..." }` applies a workflow transition at
  create time (ids from `getTransitionsForJiraIssue` on a similar issue).

On required-field errors: metadata skill → ask user → retry. Do not strip
fields blindly.

After create, return key + browse URL:
`https://opentrons.atlassian.net/browse/PROJ-123`.

## Edit fields (not status)

```text
editJiraIssue(
  cloudId="https://opentrons.atlassian.net",
  issueIdOrKey="PROJ-123",
  fields={
    "summary": "New summary",
    "description": "Updated markdown",
    "assignee": {"accountId": "<id>"},
    "labels": ["abr", "flex"]
  }
)
```

Clear a field with `null`. If a reopen is blocked because Resolution is still
set: `{ "resolution": null }` then transition.

Status does **not** belong here — use `transitionJiraIssue`.

## Comment

```text
addCommentToJiraIssue(
  cloudId="https://opentrons.atlassian.net",
  issueIdOrKey="PROJ-123",
  commentBody="Markdown body"
)
```

Pass `commentId` to update an existing comment. Optional
`commentVisibility: { "type": "group"|"role", "value": "..." }`.

## Transition status

Always list transitions first — ids are per issue, not names you invent.

```text
getTransitionsForJiraIssue(cloudId="https://opentrons.atlassian.net", issueIdOrKey="PROJ-123")
transitionJiraIssue(
  cloudId="https://opentrons.atlassian.net",
  issueIdOrKey="PROJ-123",
  transition={"id": "<id from list>"},
  fields={ }   # only if the transition screen requires fields
)
```

Match by transition **name** from the list, send the **id**. If it fails on
resolution, clear resolution (edit) and retry.

## Worklog

```text
addWorklogToJiraIssue(
  cloudId="https://opentrons.atlassian.net",
  issueIdOrKey="PROJ-123",
  timeSpent="1h 30m",
  commentBody="optional",
  started="2026-08-28T15:00:00.000+0000"
)
```

`worklogId` updates. `timeSpent` examples: `30m`, `2h`, `1d`. Omit `started` to
book now.

## Link issues

```text
getIssueLinkTypes(cloudId="https://opentrons.atlassian.net")
createIssueLink(
  cloudId="https://opentrons.atlassian.net",
  type="Blocks",
  inwardIssue="PROJ-10",    # blocker
  outwardIssue="PROJ-11",   # blocked
  comment="optional, posted on outward issue"
)
```

For **Blocks**: inward = issue that blocks, outward = issue that is blocked.
`Relates` / `Duplicate` / `Clones`: use the names returned by `getIssueLinkTypes`.

## Anti-patterns

- Creating without checking issue types / required fields
- Using `editJiraIssue` to change status
- Passing a transition **name** instead of `{ "id": "..." }`
- Guessing `customfield_*` ids
- Filing a duplicate after search hits an open match — present it first
- Logging work or commenting on the wrong key
