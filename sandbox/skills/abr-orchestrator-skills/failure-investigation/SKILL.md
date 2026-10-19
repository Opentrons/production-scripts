---
name: failure-investigation
description: Explain why an ABR driver or protocol run failed, and whether it is recurring, for the ABR Orchestrator: separate driver-process failures (registry stderr) from protocol failures on the robot (stdout markers, summaries, logs/latest), check run identity before using shared logs, and use only the summarizer and noise filters from robot-log-triage. OPEN for "why did X fail", "what went wrong on abr6", "is this the same as before". SKIP for status-only questions (fleet-status) and for recovery or protocol fixes (not an orchestrator job). ABR Orchestrator only.
---

# Failure Investigation

Goal: state what failed, where, when, and whether it has happened before, with
evidence. You report and classify. Deep root cause, deck reconciliation, and
recovery belong to the Error agent and to people.

## Step 1. Pick the run

- User gave a `run_id` → `get_run(run_id)`.
- User named a robot → `query_runs(script_id=<id>, limit default)` and take the
  newest `failed` / `crashed` / `timed_out` row, or the `running` one if they
  mean "the robot keeps erroring".
- User said "the last failure" → first id in the snapshot `failures`.

Keep `run_id`, `script_id`, `status`, `started_at`, `finished_at`, `run_dir`,
`workdir`, `tags` (robot IP), `error_excerpt`, `error_signature`.

## Step 2. Which layer failed?

| Evidence | Layer | Go to |
|---|---|---|
| Status `failed` / `crashed` / `timed_out` and a traceback in `error_excerpt` | **Driver** (local Python process) | Step 3 |
| Status `running`, or the user asks about a protocol error, or `stdout.log` shows `browse/RQA-…` | **Protocol run on the robot** | Step 4 |
| Driver ended right after a Jira line | **Both**: a protocol errored, then the driver stopped | Step 4, then Step 3 |

## Step 3. Driver failures (registry + `stderr.log`)

`error_excerpt` is the last 2 KB of stderr. Read it first. Only if it is
clipped, read more:

```bash
tail -n 60 "<run_dir>/stderr.log"
```

Patterns seen in this codebase (match on the exception, not the exact text):

| Exception / text | Likely meaning |
|---|---|
| `RuntimeError: run ended on Error screen` | `abr9` stopped by design after a protocol error |
| `EOFError` at the `Continue [y/n]?` prompt | `abr10`/`abr14` continue prompt with no stdin under the runner |
| `SystemExit: terminated by user after error` | Someone answered `n` to that prompt |
| `LookupError: no '…' row with Date Added '…'` | Protocol missing from the robot list, or Date Added changed. Fixable: `driver-repair` |
| `StepError: … did not appear … after 2 screen agents` | A launch control never appeared. `driver-repair` |
| `RecoveryPause: … paused in error recovery` | A protocol error; the run waits in recovery on the robot and was ticketed. Needs a person, then resume |
| `DashboardError: … needs a person` | The display never got back to the dashboard. Needs a person, then resume |
| Playwright `TimeoutError` (300000 ms) on a tap / `wait_for` | Expected screen never appeared: modal, wrong screen, or a stuck run |
| Playwright `TimeoutError` (600000 ms) in `wait_for_run_outcome` | `abr9` outcome wait expired; Jira was not filed |
| Connection refused / `connect_over_cdp` / `:9223` | Touchscreen unreachable: robot off, rebooting, or network |
| `requests` errors to `:31950` | Robot HTTP API unreachable during log collection |
| `KeyError: 'JIRA_EMAIL'` / `'JIRA_API_TOKEN'` | Jira credentials missing from the driver environment |
| `No runs found` | Log collection found no run on the robot |

These are hints. Quote the actual exception line. If nothing matches, say so.

Recurrence: `find_similar_failures(run_id=<id>)`. A match means the **driver
stderr** looked the same after normalization. It does not prove the same
protocol-engine error.

## Step 4. Protocol failures (robot side)

1. **Timeline from stdout.** One grep (markers explained in
   `.agents/references/registry-semantics.md`):

   ```bash
   grep -nE 'summary file: |browse/RQA-[0-9]+|Successfully collected|Traceback' "<run_dir>/stdout.log" | tail -30
   ```

   A `browse/RQA-<n>` line means the loop already filed a Bug. Report the key.
2. **Summary file**, when readable and the driver writes one after errors
   (`abr14` does; others summarize only successes). Read `Errors`, `Error
   recovery`, and `Verdict` with `read_summary(file_name=…)`, which also
   attaches it to the chat.
3. **Shared robot logs**, only if steps 1–2 do not answer the question.
   `paths.logs_dir` belongs to whichever robot was collected
   last. **Check identity first:**

   ```bash
   jq '{robot_name, run_id, status, createdAt, startedAt, completedAt, n_errors: ((.errors // [])|length)}' "<logs>/run_log.json"
   ```

   Without `jq`:

   ```bash
   python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print({k: d.get(k) for k in ("robot_name","run_id","status","createdAt","startedAt","completedAt")}, "errors:", len(d.get("errors") or []))' "<logs>/run_log.json"
   ```

   `robot_name` is the device name, not the `script_id` (the `abr6` robot
   reports `DVT2ABR6`). Use the logs only if the device name plausibly matches,
   the protocol name (`.protocol.metadata.protocolName`) is one of that
   driver's two protocols, and the timestamps fall in the window. Otherwise say
   the shared logs now belong to another run.
   If it matches, run the summarizer (read-only, small output):

   ```bash
   python3 "<triage_dir>/scripts/summarize_logs.py" "<logs>"
   ```

   Then failed commands only:

   ```bash
   jq '[(.commands // [])[] | select(.status=="failed" or .error!=null) | {commandType, startedAt, errorType: .error.errorType, errorCode: .error.errorCode, detail: .error.detail}] | .[:5]' "<logs>/run_log.json"
   ```

   Apply `<triage_dir>/references/noise-and-signals.md` (`paths.triage_dir`) before
   treating any text-log line as a finding: `stop_requested`, HTTP 403/404,
   motion-planner chatter, and feature-flag spam are noise.

You do not have `error.jpg` or the protocol source in your sandbox. Do not fill
`robot-log-triage`'s per-load map and do not propose protocol edits.

## Step 5. Answer

Include, in this order, shaped by the persona table in your instructions:

1. **What failed**: layer (driver / protocol / both), robot, time window.
2. **Evidence**: short run id, the exception or error kind/code, failing
   command if known. No file paths; a summary file you read with
   `read_summary` is already attached.
3. **Recurring?** Signature matches (driver) and prior Jira keys in stdout.
4. **Ticket status**: filed (key), not filed, or not ticket-worthy (a missing
   tip is user error).
5. **Unknowns** and what would settle them (for example "the Error agent can
   diagnose deck state from `error.jpg`").
6. **Offer** the next action you can take: file a ticket (`ticket-filing`),
   restart the driver (`run-control`).

Use "likely" only when the evidence supports it. Never state a root cause the
artifacts do not show.

## Anti-patterns

- Reading `logs/latest` without checking `robot_name` and timestamps.
- Treating `error_signature` as a protocol-error fingerprint.
- Opening Flex authoring, `error-recovery-fixit`, or `playwright-cli`.
- Dumping `api.log` or `serial.log`. Use the summarizer and small `grep` windows.
- Calling `summarize` for a failure. It summarizes the robot's latest run,
  which may not be the failed one, and takes minutes.
