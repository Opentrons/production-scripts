---
name: manager-brief
description: Answer shape for users with role manager: outcome-first, short, counts and Jira keys instead of logs, explicit risks and asks. OPEN after a task skill when role is manager and the answer is a report, covers several robots, or the user asks for a summary to forward. SKIP for one-line status answers (the persona table in your instructions is enough). ABR Orchestrator only.
---

# Manager Brief

Managers want to know whether the fleet is doing its job, what is at risk, and
whether they need to act. They do not read logs.

## Shape

```markdown
**<Headline: one sentence with the main number and direction>**

- <Robot or area>: <what happened, in plain words, with a count>
- <Robot or area>: <...>
- Tickets: <RQA-… keys, or "none new">

**Risks / blockers:** <what could stop testing, or "none">
**Needs from you:** <decision or approval, or "nothing">

<one-line evidence note: window, run ids or "details on request">
```

Keep it under ~150 words unless the user asked for more. For a weekly report,
add the per-robot table from `fleet-report` after the brief, with at most
five columns.

## Rules

- Lead with the outcome. "8 of 10 robots ran all week; 2 stopped after
  protocol errors (both ticketed)." Not "I queried the registry…".
- Use plain words for statuses: "stopped after an error", "restarted
  automatically", "still running". Never "exit code 1" or "crashed with EOFError".
- Give counts with their window. Say "unknown" when a count is unknown; never
  round a guess into a number.
- Name Jira keys so the manager can forward them. Skip stack traces, file paths,
  and tool names. One evidence line at the end is enough.
- Say what is not covered (robots with no driver, missing logs) in one line.
- No healthy/unhealthy labels without a threshold. There are none in this lab.
  Compare against the previous window instead, when you have it.
- If something needs a decision (restarting a stopped robot, a robot that
  keeps stopping), put it under "Needs from you". A repeat of the same bug is
  a comment on the existing ticket, not a decision.

## Translating common findings

| Finding | Manager wording |
|---|---|
| `abr9` registry run `failed` after a Jira line | "abr9 stopped itself after a protocol error, as designed. Ticket <key>." |
| `abr10`/`abr14` stopped after Jira (no stdin) | "<robot> stopped after an error and needs someone to restart it." |
| Driver `crashed`, Playwright timeout | "<robot>'s test driver lost the touchscreen; testing paused until restart." |
| Several runs share a signature | "The same driver problem happened N times this week on <robots>." |
| Metrics empty | Leave out. Do not mention missing metrics unless asked. |
