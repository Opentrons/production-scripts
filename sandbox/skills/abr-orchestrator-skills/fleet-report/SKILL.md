---
name: fleet-report
description: >
  Build daily, weekly, or custom-period ABR fleet reports for the ABR
  Orchestrator: per-robot driver uptime, protocol runs completed, protocol
  errors ticketed, driver stops, and recurring failures, from registry rows and
  driver stdout markers, with honest coverage caveats. OPEN after
  orchestrator-router for "weekly report", "how did the fleet do", "compare
  robots", "trend", or "uptime". SKIP for a single robot's current status
  (fleet-status) or one failure's cause (failure-investigation).
  ABR Orchestrator only.
---

# Fleet Report

A report is counts over a window, per robot, with evidence. There are no
healthy ranges in this lab. Report numbers and changes, never a judgment that
needs a threshold.

## 1. Window and comparison

Resolve the window from the snapshot `time` (UTC): "today", "this week"
(Monday 00:00 UTC to now), "last 7 days", or the user's dates. If the user
wants a comparison, the previous window is the same length immediately before.
State both windows in the answer.

## 2. Pull registry rows

`query_runs(since=<window start>)`. Follow `cursor` until it is empty or you
have every row in the window. Also include runs that started before the window
and are still `running` (`query_runs(status="running")`), because a soak
driver can span the whole week.

Per `script_id`, compute:

| Measure | How |
|---|---|
| Driver uptime | Sum of overlap between [`started_at`, `finished_at` or now] and the window |
| Driver stops | Count of `failed` + `crashed` + `timed_out` + `cancelled` that finished in the window, by status |
| Restarts | Runs with `requested_by = scheduler` started in the window |

## 3. Protocol activity

Registry runs do not count protocol runs. Start with
`protocol_outcomes(since=<window start>)`: one row per finished protocol with
`outcome` and the robot's software version (`api_version`). Count completed
and errored protocols per robot and per `api_version` from it. Each call
returns at most 20 rows, so narrow by `robot` or `software` until every group
fits.

For the part of the window before this table existed, or a robot with no rows,
fall back to the stdout markers below and say those counts have no software
version. Run one shell command over all the `run_dir`s you collected:

```bash
for d in <run_dir_1> <run_dir_2> ...; do
  f="$d/stdout.log"; [ -f "$f" ] || { echo "$d missing"; continue; }
  echo "== $d"
  grep -oE 'summary file: summaries/.* [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}-[0-9]{2}-[0-9]{2}' "$f" | sed 's/^summary file: summaries\///' | tail -200
  grep -oE 'browse/RQA-[0-9]+' "$f" | sort -u
done
```

| Measure | How | Caveat |
|---|---|---|
| Protocol runs completed | `summary file:` lines whose date falls in the window | Filename time is the Pi's local time. `abr14` also writes summaries after errors, so subtract its Jira count |
| Protocol errors ticketed | Unique `RQA-` keys | stdout lines carry no timestamp; attribute a key to the window only if the whole registry run is inside it, otherwise list it as "in a run overlapping the window" |
| Forward vs reverse | Protocol name prefix `Reverse` in the summary filename | Names are sanitized; match on the leading word |

Metrics (`compare_runs`, `metric_trend`) are usually empty today because the
drivers do not write `run_log.json` into run dirs. Call `compare_runs` once on
the window's run ids; if it returns empty maps, say "no per-run metrics are
recorded" and move on. Never estimate duration or error rates from memory.

## 4. Recurring failures

Group the window's failed/crashed rows by `error_signature`. Any signature with
two or more runs is a recurring **driver** failure; quote one `error_excerpt`
line for it. Repeated Jira keys across runs are recurring **protocol** errors
only if the user or a summary says they describe the same error; otherwise list
them without merging.

## 5. Answer

Default layout (adapt with the persona; managers get `manager-brief`):

1. One-sentence headline: robots active, protocol runs completed, protocol
   errors ticketed, change vs previous window if computed.
2. Per-robot table:

   | Robot | Software | Driver uptime | Protocol runs completed | Errors ticketed (keys) | Driver stops | Notes |
   |---|---|---|---|---|---|---|

3. Recurring failures (signature or key, count, robots).
4. Coverage: which runs had missing stdout, which counts are partial, which
   robots had no driver in the window.

For a long report, or when the user asks for a file, call
`create_artifact(title, markdown)` so it is attached to the chat. Do not write
it to scratch or give a path.

## Anti-patterns

- Counting registry runs as protocol runs.
- Reporting uptime of a driver as uptime of the robot.
- Inventing pass rates, throughput targets, or "healthy" labels.
- Dropping robots with zero activity. List them with zeros or "no driver".
- Following every tool page for a one-line "how did this week go"; give the
  headline and offer the table.
