# Jira MCP Skills

Progressive-disclosure skills for the **Atlassian Rovo MCP** (`plugin-atlassian-atlassian`).
An agent loads only the procedural knowledge a given Jira task needs. Do not
invent tool names, argument keys, or Teamwork Graph APIs — the live server
surface is the catalog in `jira-mcp-usage`.

## Two governing rules

1. **Inspect before call.** On first use in a session, discover the namespace
   and read the tool schema. If `namespaceStatus` is `needsAuth`, authenticate
   (`mcp_auth`) and rediscover. Never guess required fields.
2. **Writes need intent.** Search and read freely. Create, edit, transition,
   comment, worklog, and link only when the user asked for that write — or
   after you showed a plan and they confirmed.

## Routing index

Open `jira-mcp-usage` first for every MCP call. Then open only the sibling the
task needs:

| Priority | Skill | When |
|---|---|---|
| 1 | `jira-mcp-usage` | **MUST OPEN** first — auth, `cloudId`, invocation, tool map, safety |
| 2 | `jira-search` | Find issues, Rovo `search`, JQL, pagination, field selection |
| 2 | `jira-project-metadata` | Projects, issue types, required fields, users, link types |
| 3 | `jira-issue-lifecycle` | Get / create / edit / comment / transition / worklog / link |

Paths (from skills root `.agents/`):

```text
jira-mcp-skills/<skill-name>/SKILL.md
```

## Site defaults (this workspace)

- **cloudId:** `https://opentrons.atlassian.net` (UUID `7464f41f-d405-4f48-9d87-35e79ed15bd8` also works)
- **Search caps:** `maxResults: 10` (JQL) or `limit: 10` (CQL) unless the user asks for more
- Do **not** call `getAccessibleAtlassianResources` on every request — only if the site URL fails
