# Registry semantics

Source: `abr_runner/runner.py`, `abr_runner/migrations/001_init.sql`.

## What one registry run is

`abr-runner` launches `python3 main.py <script_id>` in the repo (`workdir`) and
supervises that process. The driver loops forward ↔ reverse protocols until it
exits. Timeout is 7 days. One registry run therefore covers many protocol runs.

Scheduling:

- A queued run starts only when no other run holds the same `script_id` **or
  the same robot IP**. Every current driver has its own IP.
- A global cap (`ABR_MAX_CONCURRENT`) and resource guards (disk, memory,
  temperature) can also hold a run in `queued`. Those show up as
  `resource_wait` events.
- Interval schedules re-enqueue a driver `interval_s` after its last run
  finished. A crashed driver on a schedule comes back on its own.
- Cancelling a scheduled run **disables that schedule** so it does not restart.

## Status → meaning

| Registry status | How it happens | What to tell the user |
|---|---|---|
| `queued` | Waiting for a slot | Not started yet; say what it is waiting on if you can tell |
| `running` | Driver process alive | Driver is looping; protocol outcomes are in `protocol_outcomes` |
| `succeeded` | Driver exited 0 | Rare. The loop is endless, so the driver ended on purpose |
| `failed` | Driver exited non-zero (for example `abr9` raises after an error) | The driver stopped. Check `stderr.log` and the last Jira/summary lines in `stdout.log` |
| `timed_out` | Ran 7 days and was stopped | Expected for a long soak; restart only if asked |
| `cancelled` | Someone cancelled it while queued or running | The robot's current protocol was not stopped |
| `crashed` | Could not start, supervision raised, or found dead after a runner restart | Driver died unexpectedly; read `stderr.log` |

## Fields that matter

| Field | Meaning | Caveat |
|---|---|---|
| `run_id` | uuid7, sortable | Cite it |
| `script_id` | Robot driver | One driver per robot |
| `requested_by`, `request_reason` | Who enqueued and why | `scheduler` for schedule restarts |
| `schedule_id` | Set if a schedule enqueued it | Interval restarts, not cron |
| `created_at`, `started_at`, `finished_at` | UTC ISO strings | `query_runs(since=…)` filters on `created_at` |
| `exit_code` | Driver exit code | No contract beyond 0 / non-zero |
| `run_dir`, `log_paths` | Absolute paths (`stdout.log`, `stderr.log`) | Read-only |
| `workdir` (from `get_run`) | Repo root on the Pi | Prefer `paths.logs_dir` and `paths.summaries_dir` from the snapshot |
| `tags` (from `get_run`) | `ip:<address>` | The robot IP the adapters use |
| `error_excerpt` | Last ≤2 KB of driver `stderr` | A Python traceback from the driver, not a protocol-engine error |
| `error_signature` | sha1 of normalized driver `stderr` | Groups **driver** failures that look alike. It does not identify protocol-engine errors |
| `summary_path` | Not set by the runner today | `read_summary` usually returns null; find summaries by name instead |
| `params` | Always `{}` today | The params schema allows no keys |

`query_runs` returns `limit` rows per call (default 20, up to 50) plus a
`next_cursor` when more exist; pass it back as `cursor`. Long strings are
clipped at 1500 characters with "… more available", and a cut list ends with
"… N more not shown".

## Protocol outcomes and software versions

`protocol_outcomes` (tool of the same name) has one row per finished robot
run, however it was started. `source` is `driver` when a driver wrote it at
the run summary screen (it has `leg` and `driver_run_id`; `outcome` is
`completed` / `error`), or `detected` when only the 30-second robot poller saw
it (`leg` empty; `outcome` is `completed` / `recovered` / `error` /
`cancelled`). Each row has `protocol_name`, `robot_run_id`, the software the
robot reported over `/health`: `api_version`, `system_version`,
`robot_serial`, and run stats: `setup_s` (created to started), `duration_s`
(started to completed), `command_count`, `error_count`, `error_recovery`.

Memory comes from SSH samples of the robot taken every poll while the run was
live: `mem_used_start/peak/end_mb` is the robot's used RAM (MemTotal minus
MemAvailable, out of `mem_total_mb`) and `server_rss_start/peak/end_mb` the
`opentrons-robot-server` process. Start and end are the first and last
samples, `mem_samples` how many. Null memory means no sample (orchestrator not
running, or no SSH key), never zero. A rising `server_rss_end_mb` across runs
on one robot is the leak signal; no healthy threshold is set, so don't invent one.

Use its `counts` (every matching run, grouped by robot, software, protocol,
leg, outcome, with `avg_duration_s`) and `total` for numbers, not summary files and not the
`outcomes` list, which holds only the newest 20 rows. Every row carries
`robot`, the driver id for its IP. A row with `api_version` null means the robot did not answer
`/health`. Outcomes from before this table existed are not in it; say so when a
period starts earlier.

The `software` filter is loose: "10.1 alpha 6" matches `10.1.0-alpha.6` and
`10.1.0a6`; "10.1" matches every 10.1 build. The tool also returns `versions`,
the recorded versions per robot. If `versions` is empty, no outcomes are
recorded yet. That does not mean no robot runs the version.

For "which robots run version X right now", use `fleet_status`: each robot has
`software` from its `/health`. It is null only when the robot did not answer.

## Metrics

`run_metrics` / `metrics.json` exist only when a `run_log.json` lands in the
run dir, which the drivers do not do today, and no orchestrator tool reads them.
No healthy ranges are defined. Never fill a gap with an estimate.

## Driver stdout markers

`stdout.log` is the per-protocol timeline for a registry run. Useful grep:

```bash
grep -nE 'summary file: |browse/RQA-[0-9]+|Successfully collected|_logs\.zip|Traceback' "<run_dir>/stdout.log" | tail -40
```

| Marker | Meaning |
|---|---|
| `summary file: summaries/<protocol> <YYYY-MM-DD HH-MM-SS>.md` | A summary was reserved for a completed protocol run (local time in the name) |
| `https://opentrons.atlassian.net/browse/RQA-<n>` | The Jira agent filed a Bug |
| `Successfully collected <robot>'s logs` | Artifacts were pulled into the shared `logs/latest` |
| a `…_logs.zip` path on its own line | The log zip that was just written |

Output that is not explicitly flushed can lag, so the newest protocol events may
not be in the file yet.
