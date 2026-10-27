---
name: driver-repair
description: Explain and fix errors in the Playwright robot drivers (protocol_runs/, utils/) for the ABR Orchestrator, then resume the driver from the phase it stopped in: read the driver checkpoint, deploy the driver agent for a code fix, apply it after approval, send the screen agent for a stuck screen, and restart with start=resume. OPEN when the user pastes a driver traceback or error (LookupError about Date Added, StepError, Playwright TimeoutError) or asks to fix or resume a driver. SKIP for protocol errors on the robot (failure-investigation) and plain start/stop (run-control). ABR Orchestrator only.
---

# Driver Repair

A driver is a Playwright script that drives one robot's touchscreen through a
loop: forward protocol, then reverse, forever. The runner runs each driver as
its own process. You can read where a driver stopped, have an agent propose a
code fix, apply it with approval, and resume the loop where it stopped.

## Step 1. Which robot, which error

- The traceback names the driver: `protocol_runs/abr2.py` means `abr2`. A
  registry run gives `script_id`.
- `driver_state(robot)` returns the checkpoint: `leg` (forward or reverse),
  `phase` (launch, run, recovery, report, reset), `step` (the launch control it was
  waiting for), `error`, `resume_would`, and `driver_running`.

## Step 2. Explain, by kind

| Error | Meaning | Fixed by |
|---|---|---|
| `LookupError: no '<name>' row with Date Added '<d>'; rows with that name: [...]` | The protocol was re-uploaded, so its Date Added on the touchscreen no longer matches the driver. The bracket lists the rows the driver did see. | Code: `fix_driver` |
| `StepError: <control> did not appear ... after 2 screen agents` | A launch control never showed up, and the driver's own screen agents could not make it visible. Either the setup flow changed (code) or the screen is in an odd state (screen). | Code if the flow changed; otherwise `fix_screen`, then resume |
| Playwright `TimeoutError` outside launch | The screen never reached the expected state | Usually screen, then resume |
| `connect_over_cdp`, `:9223`, connection refused | Touchscreen unreachable: robot off, rebooting, or network | A person. No code fix |
| `RecoveryPause: ... paused in error recovery` | A protocol run hit an error and is waiting in recovery on the robot. It was already ticketed. Phase is `recovery`. | A person recovers or cancels it on the robot, then resume. No code fix, no `fix_screen` |
| `DashboardError: ... needs a person` | Dashboard agents could not get the display home (hardware fault, door open, a modal they cannot clear) | A person clears the screen, then resume. No code fix |

Explain in one or two sentences before you act. Name the leg and phase from
the checkpoint ("it stopped while launching the forward protocol").

## Step 3. Code fix

1. `fix_driver(robot, error)` with the user's pasted text verbatim (or
   `run_id` from the registry). It runs in the background. End the turn and
   say the driver agent is working.
2. The result has `explanation`, `diff`, `fix_id`, and an `artifact` holding
   both. Give the takeaway in two or three lines: what was wrong and what
   changes (for example "Date Added for both protocols moves from 9/21/26 to
   10/13/26"). Do not paste the diff; it is attached.
3. `fix_id` is null when nothing changed or the edit did not compile
   (`compile_errors`). Say so; do not apply anything.
4. Ask before applying. Then `apply_driver_fix(fix_id)`. It pauses for
   approval. A fix fails if the code changed since it was proposed; then call
   `fix_driver` again.

## Step 4. Screen fix

A running driver handles stuck screens itself (it sends screen agents before
it gives up). Use `fix_screen(robot, goal)` only when the driver is stopped.
Make the goal one concrete state, for example "Close the modal and show the
protocol list" or "make the Start run button visible". It pauses for
approval and never starts, resumes, or cancels a run.

## Step 5. Resume

Resume only after the cause is fixed, and confirm first. Say what will happen,
from `resume_would`:

| Checkpoint phase | Resume does |
|---|---|
| `launch` | Returns to the dashboard and launches the same protocol again |
| `run` | Waits for the protocol already on the robot, then continues |
| `report` or `reset` | That protocol finished; returns to the dashboard and launches the other one |

Then `start_run(script_id, reason, params_json='{"start": "resume"}')`. To
pick the leg yourself, use `"start": "forward"` or `"start": "reverse"`.
`"start": "next"` starts whichever of the two protocols did not run last.
Add `"mode": "12/7"` to keep a 12-hour shift. If `driver_running` is set, the
driver is still going: a resume would only queue behind it.

## Anti-patterns

- Applying a fix the user has not seen or agreed to.
- Resuming before the fix is applied; it fails the same way.
- Calling `fix_screen` while the driver runs.
- Proposing protocol (Flex API) edits. Driver code is the touchscreen script, not the protocol.
