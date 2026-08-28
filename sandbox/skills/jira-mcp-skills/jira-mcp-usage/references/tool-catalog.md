# Atlassian MCP tool catalog (live)

Argument names and required fields from `plugin-atlassian-atlassian`. Re-inspect
a tool with `GetDynamicTools` if a call is rejected — the server can add fields.

Default `cloudId` for this workspace: `https://opentrons.atlassian.net`.

## Session

| Tool | Required | Notes |
|---|---|---|
| `mcp_auth` | — | Empty args. Call when `namespaceStatus` is `needsAuth`. |
| `atlassianUserInfo` | — | Current user (`account_id`, email, name). |
| `getAccessibleAtlassianResources` | — | List sites. Same `id` may appear twice (Jira vs Confluence scopes). |

## Search

| Tool | Required | Notes |
|---|---|---|
| `search` | `query` | Rovo Search across Jira + Confluence. **Default** unless the user said JQL or CQL. `cloudId` not needed. |
| `searchJiraIssuesUsingJql` | `cloudId`, `jql` | Optional: `maxResults` (max 100; default to **10**), `fields`, `nextPageToken`, `responseContentFormat`, `searchResultMode` (`issues` / `count` / `all`). Never `count` for a normal search or when paging. |
| `searchConfluenceUsingCql` | `cloudId`, `cql` | CQL is not JQL. Optional `limit` (default 25, max 250; prefer **10**), `cursor`. |

## Read Jira

| Tool | Required | Notes |
|---|---|---|
| `getJiraIssue` | `cloudId`, `issueIdOrKey` | Default fields: summary, description, status, issuetype, priority, labels, components, assignee, reporter, created, updated, resolution, project. Pass `fields: ["*all"]` for custom fields; include `"comment"` for comments. |
| `fetch` | `id` | ARI only, e.g. `ari:cloud:jira:<cloudId>:issue/10107`. Do not use for issue keys. |
| `getJiraIssueRemoteIssueLinks` | `cloudId`, `issueIdOrKey` | Optional `globalId`. |

## Project / type / user metadata

| Tool | Required | Notes |
|---|---|---|
| `getVisibleJiraProjects` | `cloudId` | `action`: `view` / `browse` / `edit` / `create` (default `create`). `maxResults` max 50. `expandIssueTypes` default true. |
| `getJiraProjectIssueTypesMetadata` | `cloudId`, `projectIdOrKey` | Lists types (Task, Bug, Story, Epic, …) with ids. |
| `getJiraIssueTypeMetaWithFields` | `cloudId`, `projectIdOrKey`, `issueTypeId` | `requiredFieldsOnly` default **true**. Set `false` only when you need optional/custom fields. |
| `lookupJiraAccountId` | `cloudId`, `searchString` | Name or email. Ambiguous matches → ask the user. |
| `getIssueLinkTypes` | `cloudId` | Names like Blocks, Duplicate, Relates, Clones. |

## Write Jira

| Tool | Required | Notes |
|---|---|---|
| `createJiraIssue` | `cloudId`, `projectKey`, `issueTypeName`, `summary` | Optional: `description`, `parent` (subtasks), `assignee_account_id`, `additional_fields` (priority, labels, components, fixVersions, custom fields), `transition`, `contentFormat`. |
| `editJiraIssue` | `cloudId`, `issueIdOrKey`, `fields` | Object keyed by field name / `customfield_*`. Clear with `null`. After edit, returns default read fields. |
| `addCommentToJiraIssue` | `cloudId`, `issueIdOrKey`, `commentBody` | Pass `commentId` to **update**. Optional `commentVisibility` `{type: group\|role, value}`. |
| `getTransitionsForJiraIssue` | `cloudId`, `issueIdOrKey` | Always call before `transitionJiraIssue`. |
| `transitionJiraIssue` | `cloudId`, `issueIdOrKey`, `transition` | `transition` is `{ "id": "<id>" }`. Optional `fields` for transition screens. |
| `addWorklogToJiraIssue` | `cloudId`, `issueIdOrKey`, `timeSpent` | e.g. `2h`, `30m`, `4d`. `worklogId` updates. Optional `started` ISO-8601, `commentBody`. |
| `createIssueLink` | `cloudId`, `inwardIssue`, `outwardIssue`, `type` | For **Blocks**: inward = blocker, outward = blocked. |

### `additional_fields` / `fields` shapes

```json
{
  "priority": { "name": "High" },
  "labels": ["abr", "flex"],
  "components": [{ "name": "Backend" }],
  "fixVersions": [{ "name": "v1.2" }],
  "customfield_10001": "value"
}
```

Clear a field on edit: `{ "resolution": null }`.

## Confluence (same namespace)

| Tool | Required | Notes |
|---|---|---|
| `getConfluenceSpaces` | `cloudId` | Filter by `keys`, `ids`, `type`, `status`. `limit` max 250. |
| `getPagesInConfluenceSpace` | `cloudId`, `spaceId` | Optional `title`, `cursor`, `limit`. |
| `getConfluencePage` | `cloudId`, `pageId` | `pageId` may be numeric or tiny-link id (`/wiki/x/Fc1bBw` → `Fc1bBw`). Prefer `contentFormat: "markdown"`. |
| `getConfluencePageDescendants` | `cloudId`, `pageId` | |
| `getConfluencePageFooterComments` | `cloudId`, `pageId` | |
| `getConfluencePageInlineComments` | `cloudId`, `pageId` | |
| `getConfluenceCommentChildren` | `cloudId`, `commentId`, `commentType` | `commentType`: `footer` or `inline`. |
| `createConfluencePage` | `cloudId`, `spaceId`, `body` | Optional `title`, `parentId`, `status` (`current`/`draft`). |
| `updateConfluencePage` | `cloudId`, `pageId`, `body` | Optional `title`, `parentId`, `spaceId` (only when moving), `versionMessage`. |
| `createConfluenceFooterComment` | `cloudId`, `body` | Needs `pageId` for a new thread. |
| `createConfluenceInlineComment` | `cloudId`, `body` | Top-level needs `pageId` + `inlineCommentProperties` (exact text + match count/index from a prior page fetch). Replies: `parentCommentId` only. |
