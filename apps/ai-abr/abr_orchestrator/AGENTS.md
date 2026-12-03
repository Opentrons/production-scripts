# ABR orchestrator context

ABR is the Opentrons Flex assay-robot fleet. These machines run protocol soaks in the lab. This is not a video, player, or CDN system.

## Drivers

Each driver is a long-running process:

```text
python main.py <robot>
python main.py custom-<driver_id>
```

Built-in robots: `abr1`, `abr2`, `abr4`, `abr5`, `abr6`, `abr7`, `abr9`, `abr10`, `abr14`, and `dvt10`. Users can also register custom drivers (`custom-<driver_id>`) from the **Custom drivers** page or the custom-driver agent.

Each driver controls its own robot. The runner supervises the local process (`stdout`, `stderr`, heartbeat, and timeout). Cancel stops that local process group only and does not contact the robot.

Every built-in driver runs `utils/soak.py` in a forward and reverse loop: launch, run, report, and reset. Custom drivers use the same soak loop with `forward_reverse`, `single_repeat`, or `once` loop modes, optional Opentrons 10.2+ camera preferences, runtime parameters, and toggles for the summary and Jira agents.

A checkpoint per robot records the leg, phase, launch step, and stopping error (`driver_state`). `python main.py <driver> [mode] resume` continues from that checkpoint. `next` starts the protocol that did not run last on the robot. A launch control that does not appear within `ABR_STEP_TIMEOUT_S` (default 600 seconds) gets up to two screen agents before the driver stops with `StepError`. A display that does not reach the dashboard after `ABR_MAX_DASHBOARD_AGENTS` (default 10) dashboard agents stops the driver with `DashboardError`, and a person must clear the screen before a resume. A run that pauses in error recovery is ticketed, and the driver stops with `RecoveryPause` while leaving the run paused. After a person recovers or cancels it on the robot, `resume` waits for that run to end and does not ticket it again.

## Logs

Collected logs live in `sandbox/logs/latest/`:

| File | What it is |
|---|---|
| `run_log.json` | Primary record: `status`, `commands`, `errors`, `hasEverEnteredErrorRecovery` |
| `api.log` | Protocol engine tracebacks |
| `server.log` | Robot-server HTTP |
| `serial.log` | Firmware and CAN |
| `touchscreen.log` | On-device app |
| `weston.log` | Display compositor |
| `odd_console.log` | CSV with `timestamp,level,message` |
| `calibration.json` | Deck and instrument offsets |

`stop_requested` lines are teardown noise. A missing tip is user error and is not a Jira bug.

`api.log` failure shape with identifiers removed:

```text
Aug 10 15:20:38 <thread> opentrons-api[<pid>]: Exception raised by protocol
opentrons.protocol_engine.errors.error_occurrence.ProtocolCommandFailedError: Error 4000 GENERAL_ERROR (ProtocolCommandFailedError): RunStoppedError: Run was cancelled
```

`ProtocolCommandFailedError` wrapping `RunStoppedError` means the run stopped. Read `run_log.json` for the failed command before treating a text log line as the cause.

## Run directories

The runner writes one directory per supervised process:

```text
<state>/runs/YYYY-MM-DD/<run_id>/
	stdout.log
	stderr.log
	run.json
	metrics.json    # only when a run_log.json was parsed
```

`<state>` is the runner state directory. `metrics.json` can contain these fields:

| Name | Meaning |
|---|---|
| `command_count` | Length of `commands` |
| `error_count` | Length of `errors` |
| `duration_s` | `completedAt` minus `startedAt`, when both parse |
| `error_recovery` | `1.0` when `hasEverEnteredErrorRecovery` is true |

Healthy ranges are not set. Do not invent thresholds.
