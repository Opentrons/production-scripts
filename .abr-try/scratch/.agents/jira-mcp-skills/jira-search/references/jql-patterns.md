# JQL patterns

Always include `project = KEY` when the project is known. Default
`ORDER BY updated DESC` unless the user wants priority or created.

## Open work

```jql
project = KEY AND status != Done ORDER BY priority DESC, updated DESC
project = KEY AND status IN ("To Do", "In Progress", "In Review")
project = KEY AND assignee is EMPTY AND status != Done
project = KEY AND assignee = currentUser() AND status != Done
```

## Bugs / errors

```jql
project = KEY AND type = Bug AND (text ~ "error signature" OR summary ~ "error signature") ORDER BY created DESC
project = KEY AND type = Bug AND text ~ "component keywords" ORDER BY updated DESC
project = KEY AND type = Bug AND created >= -30d ORDER BY created DESC
```

## Time windows

```jql
project = KEY AND updated >= -7d ORDER BY updated DESC
project = KEY AND created >= -14d
project = KEY AND resolved >= -7d AND status = Done ORDER BY resolved DESC
project = KEY AND duedate < now() AND status != Done
```

## Priority / blocked

```jql
project = KEY AND status != Done AND priority IN (Highest, High)
project = KEY AND status = Blocked
```

## Parent / epic

```jql
parent = EPIC-1 AND status != Done
```

Older boards may still use `"Epic Link" = EPIC-1`.

## Text

```jql
project = KEY AND text ~ "tip rack"
project = KEY AND summary ~ "Overpressure"
```

Keep the phrase short. Run a second query with an alternate wording rather than
OR-ing five synonyms into one clause.

## Counts

Only when asked for a total and you have no trusted number:

```text
searchJiraIssuesUsingJql(..., searchResultMode="count")
```

Reuse that number; do not recount on every page.
