---
name: jira-mcp-usage
description: >
  Atlassian Rovo MCP connection, authentication, cloudId, tool invocation, and
  the live Jira tool map. MUST OPEN first for every Jira or Confluence MCP call
  — search, create ticket, comment, transition, lookup project, or "use the
  Jira MCP". SKIP never when talking to Atlassian. Do not invent tool names.
  Sibling skills: jira-search, jira-project-metadata, jira-issue-lifecycle.
---

# Jira MCP Usage

Namespace: **`plugin-atlassian-atlassian`**. Endpoint: `https://mcp.atlassian.com/v1/mcp`.
This is the Atlassian Rovo MCP (Jira + Confluence). There is no separate "Jira-only"
server in this plugin.

## Session bootstrap (every new conversation)

1. Discover the namespace. If `namespaceStatus` is `needsAuth` (or a call fails
   with an auth error), call `mcp_auth` with empty arguments, then rediscover.
2. Read the schema for a tool before the first call of that tool in the session.
3. Set `cloudId` once and reuse it (see below).
4. Then call tools. Open a sibling skill only if the task needs search, metadata,
   or writes.

Do not invent tools that are not in the live list. Teamwork Graph tools
(`getTeamworkGraphContext`, etc.) are **not** on this server.

## cloudId

Almost every tool requires `cloudId` (UUID **or** site URL). Default for this
workspace:

```text
https://opentrons.atlassian.net
```

UUID equivalent (same site): `7464f41f-d405-4f48-9d87-35e79ed15bd8`. Prefer the
hostname.

| Situation | What to pass |
|---|---|
| Known Opentrons site | `https://opentrons.atlassian.net` — do **not** list resources first |
| User pasted `https://foo.atlassian.net/browse/ABC-1` | Try hostname `foo.atlassian.net` (or full origin) as `cloudId` |
| Site URL fails or site is unknown | `getAccessibleAtlassianResources` (no args), then use returned `id` or `url` |
| `search` (Rovo) | `cloudId` is **not** required — derived from the token |
| `fetch` (ARI) | Pass `id` only — cloudId is extracted from the ARI |

`getAccessibleAtlassianResources` returns one row per product scope on the same
site (Jira scopes and Confluence scopes can appear as two entries with the same
`id`). Cache `cloudId` for the rest of the session.

## How to invoke (Cursor)

Discover, then call. Always include a one-sentence `mcpDetails.description`
of the outcome (no tool names or argument keys in that sentence).

```text
GetDynamicTools  namespace=plugin-atlassian-atlassian  [toolName=<name> on first use]
CallDynamicTool  namespace=plugin-atlassian-atlassian  toolName=<name>
                 arguments={ ...schema fields only... }
                 mcpDetails.description="<what this call will do>"
```

Schemas set `additionalProperties: false`. Extra keys are rejected. Match
enums and required fields exactly.

If the host already bound MCP tools as named functions, call them by the same
`toolName` with the same arguments — the field contract does not change.

## Content formats

| Param | Values | Use |
|---|---|---|
| `contentFormat` | `markdown` (default for Jira), `adf`, Confluence also `html` | Bodies you **write** |
| `responseContentFormat` | `markdown`, `adf` | Bodies you **read** |

Prefer `markdown` unless you are round-tripping ADF/HTML. Confluence HTML must
follow ADF nesting (see each Confluence tool's `body` description); never wrap
in `<html>`/`<body>`. Do not invent opaque IDs (`data-user-id`, media IDs) —
copy them from fetched content.

## Tool map (Jira)

Open `jira-search` or `jira-issue-lifecycle` for the workflow. Use this table
to pick the tool:

| Job | Tool | Required args |
|---|---|---|
| Who am I? | `atlassianUserInfo` | (none) |
| Resolve site | `getAccessibleAtlassianResources` | (none) |
| Cross-product search | `search` | `query` |
| JQL search | `searchJiraIssuesUsingJql` | `cloudId`, `jql` |
| Get issue | `getJiraIssue` | `cloudId`, `issueIdOrKey` |
| Fetch ARI from `search` | `fetch` | `id` (ARI) |
| List projects | `getVisibleJiraProjects` | `cloudId` |
| Issue types in project | `getJiraProjectIssueTypesMetadata` | `cloudId`, `projectIdOrKey` |
| Create-field metadata | `getJiraIssueTypeMetaWithFields` | `cloudId`, `projectIdOrKey`, `issueTypeId` |
| Lookup user | `lookupJiraAccountId` | `cloudId`, `searchString` |
| Create issue | `createJiraIssue` | `cloudId`, `projectKey`, `issueTypeName`, `summary` |
| Edit fields | `editJiraIssue` | `cloudId`, `issueIdOrKey`, `fields` |
| Comment | `addCommentToJiraIssue` | `cloudId`, `issueIdOrKey`, `commentBody` |
| List transitions | `getTransitionsForJiraIssue` | `cloudId`, `issueIdOrKey` |
| Change status | `transitionJiraIssue` | `cloudId`, `issueIdOrKey`, `transition` |
| Worklog | `addWorklogToJiraIssue` | `cloudId`, `issueIdOrKey`, `timeSpent` |
| Link types | `getIssueLinkTypes` | `cloudId` |
| Link two issues | `createIssueLink` | `cloudId`, `inwardIssue`, `outwardIssue`, `type` |
| Remote links | `getJiraIssueRemoteIssueLinks` | `cloudId`, `issueIdOrKey` |

Confluence lives on the **same** namespace (`getConfluencePage`,
`searchConfluenceUsingCql`, `createConfluencePage`, …). Use it only when the
user asked for docs/pages.

Full argument notes: [references/tool-catalog.md](references/tool-catalog.md).

## Safety

- **Read/search:** go ahead.
- **Write** (create, edit, transition, comment, worklog, link, Confluence
  create/update): only when the user asked, or after you presented the payload
  and they confirmed.
- Actions run as the authenticated user and honor their Jira permissions.
- Do not bulk-create or bulk-transition without an explicit request.

## Failures

| Symptom | Fix |
|---|---|
| `needsAuth` / 401 | `mcp_auth`, rediscover, retry once |
| Unknown `cloudId` | Retry with `https://opentrons.atlassian.net`, then list resources |
| Missing required field on create | `getJiraIssueTypeMetaWithFields` (`requiredFieldsOnly: true`), ask user, retry via `additional_fields` |
| Cannot transition | `getTransitionsForJiraIssue`; if resolution is stuck, `editJiraIssue` with `{ "resolution": null }` then transition |
| Empty search | Broaden JQL; try `search` (Rovo) if the user did not specify JQL |
| Tool not in catalog | Do not invent a substitute. Say the MCP cannot do it. |

## Next skill

| Task | Open |
|---|---|
| Find / list / count issues | `jira-search` |
| Project key, issue type, required fields, assignee | `jira-project-metadata` |
| Get / create / edit / comment / transition / link | `jira-issue-lifecycle` |
