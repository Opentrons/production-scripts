---
name: jira-project-metadata
description: >
  Resolve Jira project keys, issue types, required create-fields, assignees,
  and link types via the Atlassian MCP. OPEN after jira-mcp-usage when the
  project is unknown, create would fail on required fields, or a name must
  become an accountId. SKIP when project key, type name, and assignee id are
  already known.
---

# Jira Project Metadata

Open `jira-mcp-usage` first. Default `cloudId`: `https://opentrons.atlassian.net`.

Call metadata tools **before** `createJiraIssue` / `createIssueLink` when any
of project, type, required fields, or assignee is unknown. Cache results for
the session (same project + type).

## Projects

```text
getVisibleJiraProjects(
  cloudId="https://opentrons.atlassian.net",
  action="create",          # view | browse | edit | create
  searchString="optional name fragment",
  maxResults=50
)
```

Use `action="create"` when you will file tickets, `view`/`browse` when
read-only. If the user gave a name not a key, search then confirm the key.
Do not invent keys.

## Issue types

```text
getJiraProjectIssueTypesMetadata(
  cloudId="https://opentrons.atlassian.net",
  projectIdOrKey="KEY"
)
```

Pick from the returned names. Typical mapping:

| Intent | Prefer (if present) |
|---|---|
| Defect / error | `Bug` |
| Meeting action / chore | `Task` |
| User-facing work | `Story` |
| Theme / parent of many tickets | `Epic` — create first, then children with `parent` |
| Child of a story/task | type whose name is Subtask (or similar); pass `parent` |

Never hard-code `"Task"` without checking. Never use Epic/Subtask unless that
is what the user asked for.

## Required fields (create)

```text
getJiraIssueTypeMetaWithFields(
  cloudId="https://opentrons.atlassian.net",
  projectIdOrKey="KEY",
  issueTypeId="<id from previous call>",
  requiredFieldsOnly=true
)
```

Leave `requiredFieldsOnly` true unless you must list optional/custom fields.
Map each required field:

- Has a dedicated `createJiraIssue` param (`summary`, `description`,
  `assignee_account_id`, `parent`) → use that param.
- Anything else (priority, labels, components, fix versions, `customfield_*`)
  → `additional_fields`.

If a required field has no default and the user did not provide it, **ask** —
do not guess custom-field values.

## Assignees

```text
lookupJiraAccountId(
  cloudId="https://opentrons.atlassian.net",
  searchString="name or email"
)
```

| Result | Action |
|---|---|
| One match | Use `accountId` as `assignee_account_id` |
| Zero | Offer unassigned, or ask for email |
| Several | List displayName + email; wait |

`atlassianUserInfo` is the **current** user only (for "assign to me").

## Link types

```text
getIssueLinkTypes(cloudId="https://opentrons.atlassian.net")
```

Use the returned `name` in `createIssueLink`. For **Blocks**: `inwardIssue` =
blocker, `outwardIssue` = blocked.

## Anti-patterns

- Creating an issue without listing types for that project
- Passing priority/labels as top-level `createJiraIssue` args (they belong in
  `additional_fields`)
- Reusing an `issueTypeId` from a different project
- Looking up the same person twice in one session
