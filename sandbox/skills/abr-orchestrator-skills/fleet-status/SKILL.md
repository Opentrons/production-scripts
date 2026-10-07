---
name: fleet-status
description: >
  Answer "what is running", "status of abr6", "is the fleet healthy", and "what
  happened overnight / since <time>" for the ABR Orchestrator, using registry
  tools first and driver stdout second. OPEN after orchestrator-router for any
  current-state or recent-history question about one robot or the fleet.
  SKIP for root-cause questions (failure-investigation), starting or stopping
  drivers (run-control), and period reports or trends (fleet-report).
  ABR Orchestrator only.
---

# Fleet Status

Goal: tell the user what each relevant robot driver is doing now, and what
happened in the window they asked about, with run ids as evidence.

## Workflow

### 1. Resolve scope

- **Robot(s).** Map names to `script_id`s. "The Olink robot" → `abr6`; check
  `orchestrator-router/references/fleet-catalog.md` only if the name is not a
  `script_id`. `abr7` and `abr14` are the same robot; report both.
- **Window.** Use the snapshot `time` (UTC). If the user gives no window,
  "overnight" means the last 12 hours and "recently" the last 24. Say which
  window you used. `since` must be an ISO timestamp in UTC.

### 2. Current state (one call)

`query_runs(status="running")` → every live driver. Then
`query_runs(status="queued")` only if the snapshot `queue_depth` is non-zero.

A driver that is `running` is looping. That is not the same as "the robot is
fine". To say what the robot did recently, go to step 4.

### 3. Recent history (one call per robot, or one fleet-wide)

`query_runs(script_id=<id>, since=<window start>)` for one robot, or
`query_runs(since=<window start>)` for the fleet. Follow `cursor` only if the
user asked for everything in a long window.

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
`orchestrator-router/references/registry-semantics.md`.

If summaries are readable (`<workdir>/sandbox/summaries/` exists), you may read
the `Verdict` line of the newest one per robot:

```bash
grep -n -A1 -i 'verdict' "<workdir>/sandbox/summaries/<file>.md" | head -4
```

### 5. Answer

Lead with a one-line fleet or robot state. Then a compact table:

| Robot | Driver | Since | Protocol runs completed | Jira filed | Notes |
|---|---|---|---|---|---|

Use `unknown` for anything you did not check. Shape it with the router's
persona table.

## Anti-patterns

- Calling a `running` driver "healthy" without looking at its stdout markers
  when the user asked what happened.
- Reporting `failed` as "the protocol failed". It means the driver process exited.
- Reading `logs/latest` to answer a status question. It may belong to another robot.
- Following every `cursor` page for a simple "what's running".
- Calling `summarize` to answer a plain status question. It starts a new, slow
  summary of the robot's latest protocol run. Call it when the user asks for
  a summary.
