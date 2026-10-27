---
name: run-control
description: Start, stop, or restart a robot driver through the runner for the ABR Orchestrator: pre-start checks, the one-driver-per-robot rule, what cancel really stops, retry limits, and role permissions. OPEN whenever the user asks to start, run, stop, cancel, restart, or pause a robot or driver. SKIP for status-only questions (fleet-status) and for touchscreen actions (not an orchestrator job). ABR Orchestrator only.
---

# Run Control

You can enqueue and cancel driver processes. You cannot touch the robot. The
runner owns execution; you only ask it.

## Permissions (enforced by the tools, mirror them in your answer)

| Action | Tool | Roles | Approval |
|---|---|---|---|
| Start | `start_run(script_id, reason, params_json="{}")` | developer, operator, admin | no |
| Cancel | `cancel_run(run_id, reason)` | operator, admin | **yes** |

If the role lacks the tool, say who can do it. Do not look for a workaround.

## Start a driver

1. **Resolve the robot** to one `script_id` (`list_scripts` if unsure). If the
   user named a protocol, map it with
   `.agents/references/fleet-catalog.md`.
2. **Check for a live or queued driver** on that robot:
   `query_runs(script_id=<id>, status="running")` and `status="queued"`.
   - Already running → say so with the `run_id`; do not enqueue a second one.
   - Already queued → say so; do not enqueue again.
3. **Retry limit.** If the last run of this driver ended `failed` or `crashed`,
   and the user is asking to start it again, you may enqueue **once**. If it
   already failed again after an earlier retry, stop and ask before enqueueing.
4. **Confirm, then enqueue.** Restate robot, `script_id`, and what will happen:
   "This starts the `abr6` driver; it loops Olink forward and reverse until
   stopped." Then call `start_run(script_id, reason=<user's words, short>)`.
   `params_json` is `"{}"` for a fresh start (forward). To continue a driver that
   stopped, pass `'{"start": "resume"}'` after `driver_state` (see
   `driver-repair`); `"forward"` or `"reverse"` picks the first leg.
   `'{"start": "next"}'` reads the robot's newest run and starts the other
   protocol. If that read fails, or the protocol is neither of the driver's
   two, it starts forward.
5. **Report** the returned `run_id` and that it is queued. It runs when the
   runner claims it (one slot per robot, plus resource guards).

### Pre-start conditions you must mention

- The robot touchscreen must be on the protocols list with no modal and no run
  in progress, or the first launch will block. Exception: `abr14` expects a
  run already in progress and waits for it.
- Both protocols must already be uploaded to the robot with the Date Added
  the driver expects. You cannot check that; say so if the user changed protocols.

## Stop a driver

1. Find the live run: `query_runs(script_id=<id>, status="running")` (or
   `queued`).
2. Tell the user, before calling the tool:
   - Cancel stops the **local driver process only**. The protocol currently on
     the robot keeps running to its end, and nothing will start the next one.
   - If the run came from a schedule, cancelling **disables that schedule**.
3. Call `cancel_run(run_id, reason)`. It pauses for human approval. Report
   that the request is waiting for approval and what it will do.

To actually stop motion on the robot, a person must use the touchscreen.

## Restart

Restart = cancel (approval) → wait until `get_run` shows `cancelled` → start.
Do not enqueue the new run before the old one has ended; it would just wait
behind the same robot slot.

## Anti-patterns

- Telling the user cancel "stopped the robot".
- Passing parameters other than `mode` and `start` in `params_json`; the
  schema rejects any other key. `mode` is `"24/7"` (default, loops until
  stopped) or `"12/7"` (stops before a protocol that would end past 12
  hours). `start` is `"forward"` (default), `"reverse"`, `"resume"`, or `"next"`.
- Retrying a driver in a loop because it keeps failing.
- Starting a driver to "check" a robot. Use `fleet-status`.
