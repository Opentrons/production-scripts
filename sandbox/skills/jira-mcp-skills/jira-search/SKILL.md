---
name: jira-search
description: >
  Find Jira issues (and Confluence hits) through the Atlassian MCP. Use for
  search tickets, JQL, Rovo search, list open bugs, find duplicates, sprint
  queries, or "what is in project X". OPEN after jira-mcp-usage. SKIP when
  the issue key is already known (use getJiraIssue) or the task is a write.
---

# Jira Search

Open `jira-mcp-usage` first. Default `cloudId`: `https://opentrons.atlassian.net`.
Cap results: **`maxResults: 10`** / **`limit: 10`** unless the user asks for more.

## Which search tool

| User said | Tool |
|---|---|
| Natural language, "find tickets about…", unknown system | `search` (Rovo) — **default** |
| Explicit JQL, or you need filters/order/fields/paging | `searchJiraIssuesUsingJql` |
| Explicit CQL / Confluence-only | `searchConfluenceUsingCql` |
| Already have `PROJ-123` | `getJiraIssue` (lifecycle skill) — do not search |
| Result is an ARI (`ari:cloud:jira:…`) | `fetch` with that `id` |

The MCP description is binding: **always `search` unless the user (or this
skill) used the words JQL or CQL.**

## Rovo `search`

```text
search(query="tip pickup failure Flex")
```

`cloudId` is omitted. Query = short keywords, not a sentence. If hits are
issue keys, follow up with `getJiraIssue`. If hits are ARIs, use `fetch`.

## JQL `searchJiraIssuesUsingJql`

```text
searchJiraIssuesUsingJql(
  cloudId="https://opentrons.atlassian.net",
  jql="project = PROJ AND status != Done ORDER BY updated DESC",
  maxResults=10,
  fields=["summary", "status", "issuetype", "priority", "assignee", "updated"]
)
```

- `searchResultMode` default `issues`. Use `count` **only** when the user asked
  for a total and you do not already have one. Use `all` only if you need both.
  Never `count` when passing `nextPageToken`.
- Page with `nextPageToken` from the previous response. Keep the same `jql`.
- Default fields match `getJiraIssue`. Add `"comment"` only if you need comments
  in the list. Use `fields: ["*all"]` sparingly (huge).
- `responseContentFormat`: `markdown` unless round-tripping ADF.

Do not request totals on every query.

## Query construction

Keywords only. Multiple narrow searches beat one overloaded query.

```text
# good
text ~ "tip pickup" AND type = Bug
summary ~ "Overpressure" AND created >= -30d

# bad — whole error dump, too many ANDs, guessing custom field ids
```

JQL `~` is contains; quote phrases. Escape inner quotes. Project keys are
unquoted tokens (`project = ABC`). Unknown project →
`getVisibleJiraProjects` (metadata skill), do not guess.

Patterns: [references/jql-patterns.md](references/jql-patterns.md).

## After search

1. Summarize keys, summaries, statuses — do not dump raw JSON.
2. Fetch full issue only for the 1–3 that the user will act on.
3. For duplicate triage: search error signature, then component, then symptom
   (separate JQLs). Present matches **before** creating a new issue.

## Anti-patterns

- Calling `getAccessibleAtlassianResources` before every search
- Using `searchJiraIssuesUsingJql` when the user did not need structured JQL
  (use `search`)
- `maxResults` > 10 without a reason
- `searchResultMode: "count"` on a browse
- Treating Rovo snippets as full descriptions — fetch the issue/page
