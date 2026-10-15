---
name: fleet-status
description: Answer "what happened overnight / since <time>" on one robot or the fleet for the ABR Orchestrator: live state from fleet_status first, then registry driver runs and driver stdout for the window. OPEN when the user asks what happened over a window. A plain "how is abr6" or "what's running" needs only fleet_status, not this skill. SKIP for root-cause questions (failure-investigation), starting or stopping drivers (run-control), and period reports or trends (fleet-report). ABR Orchestrator only.
---

# Fleet Status

Goal: tell the user what each relevant robot driver is doing now, and what
happened in the window they asked about, with run ids as evidence.

## Workflow

### 1. Resolve scope

- **Robot(s).** Map names to `script_id`s. "The Olink robot" → `abr6`; check
  `.agents/references/fleet-catalog.md` only if the name is not a
  `script_id`. Each driver is its own robot.
- **Window.** Use the snapshot `time` (UTC). If the user gives no window,
  "overnight" means the last 12 hours and "recently" the last 24. Say which
  window you used. `since` must be an ISO timestamp in UTC.

### 2. Current state (one call per robot, or one fleet-wide)

- **Named robots.** `fleet_status(robot="abr6")` for each robot the user
  named, all in the same turn. It returns only that robot: reachability, live
  protocol runs, latest run, active driver, and recent Jira keys. Do not pull
  the whole fleet to answer about one robot.
- **Whole fleet** ("what's running", "is the fleet healthy"):
  `fleet_status()` with no robot.

`fleet_status` reads the robot's own API, so it sees protocols the registry
does not. For driver processes only, `query_runs(script_id=<id>,
status="running")` (drop `script_id` for the fleet). Call
`query_runs(status="queued")` only if the snapshot `queue_depth` is non-zero.

A driver that is `running` is looping. That is not the same as "the robot is
fine". To say what the robot did recently, go to step 4.

### 3. Recent history (one call per robot, or one fleet-wide)

`query_runs(script_id=<id>, since=<window start>)` for one robot, or
`query_runs(since=<window start>)` for the fleet. When `next_cursor` is set,
pass it back as `cursor` only if the user asked for everything in a long window.

Group by status. For each `failed`, `crashed`, or `timed_out` row, keep
`run_id`, `script_id`, `finished_at`, and the first line of `error_excerpt`.
Do not explain causes here; offer `failure-investigation` instead.

### 4. Protocol-level events (only when asked "what happened")

For a running or recently finished driver, `get_run(run_id)` gives `run_dir`.
Then one grep:

```bash
grep -nE 'summary file: |browse/RQA-[0-9]+|Successfully collected|Traceback' "<run_dir>/stdout.log" | tail -30
```

Count completed protocol runs (`summary file:` lines), Jira filings
(`browse/RQA-…`), and tracebacks in the window. Marker meanings are in
`.agents/references/registry-semantics.md`.

You may read the `Verdict` line of the newest summary per robot under
`paths.summaries_dir`:

```bash
grep -n -A1 -i 'verdict' "<summaries_dir>/<file>.md" | head -4
```

### 5. Answer

Lead with a one-line fleet or robot state. Then a compact table:

| Robot | Driver | Since | Protocol runs completed | Jira filed | Notes |
|---|---|---|---|---|---|

Use `unknown` for anything you did not check. Shape it with the persona
table in your instructions.

## Anti-patterns

- Calling a `running` driver "healthy" without looking at its stdout markers
  when the user asked what happened.
- Reporting `failed` as "the protocol failed". It means the driver process exited.
- Reading `logs/latest` to answer a status question. It may belong to another robot.
- Answering "how is abr6" from `query_runs` alone. An empty registry does not
  mean the robot is idle; `fleet_status` is the source for current state.
- Following every `next_cursor` page for a simple "what's running".
- Calling `fleet_status()` with no robot when the user asked about one robot.
  It returns every robot and buries the answer.
- Calling `summarize` to answer a plain status question. It starts a new, slow
  summary of the robot's latest protocol run. Call it when the user asks for
  a summary.
