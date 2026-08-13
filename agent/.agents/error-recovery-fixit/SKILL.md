---
name: error-recovery-fixit
description: >-
  Issue Opentrons protocol-engine fixit commands during error recovery via the
  HTTP API (or a Jupyter/Python REPL). Use when the user asks about error
  recovery, AWAITING_RECOVERY, fixit commands, recovering a stuck run, gripper
  recovery, stacker recovery, or driving the robot while a protocol is paused
  on an error — not for normal protocol authoring or Jupyter exclusive-hardware
  execute mode.
---

# Error Recovery Fixit Commands

During a Flex (or OT-2) protocol run, recoverably failed commands put the run in
`awaiting-recovery` (or `awaiting-recovery-paused` /
`awaiting-recovery-blocked-by-open-door`). Clients recover by posting
**fixit** commands, then resuming.

This is what the App/ODD Error Recovery UI does. You can do the same from
`curl`, a Python REPL, or Jupyter **as an HTTP client**.

## When this applies

| Approach | Works during error recovery? |
| --- | --- |
| HTTP `POST /runs/{id}/commands` with `"intent": "fixit"` | Yes |
| Jupyter / REPL using `requests` (or similar) against robot-server | Yes |
| Jupyter `opentrons.execute.get_protocol_api()` | **No** — fights robot-server for hardware; stopping the server kills the run |

## Quick workflow

1. Confirm run status is recovery-related (`awaiting-recovery*`).
2. Gather IDs from `GET /runs/{runId}` (labware, pipettes, modules) and the failed command id.
3. `POST` one or more commands with `"intent": "fixit"` (use `waitUntilComplete=true`).
4. When the fixit queue is empty, `POST` a resume action.
5. Or cancel with `"actionType": "stop"`.

### Discover current run

```bash
# List runs; use the one with "current": true
curl -s http://<robot-ip>:31950/runs | jq '.data[] | {id, status: .status, current}'
```

```python
import requests

ROBOT = "http://<robot-ip>:31950"
runs = requests.get(f"{ROBOT}/runs").json()["data"]
run = next(r for r in runs if r.get("current"))
run_id, status = run["id"], run["status"]
```

### Post a fixit command

```python
def fixit(run_id: str, command: dict, failed_command_id: str | None = None):
    params = {"waitUntilComplete": "true"}
    if failed_command_id:
        params["failedCommandId"] = failed_command_id
    r = requests.post(
        f"{ROBOT}/runs/{run_id}/commands",
        params=params,
        json={"data": {**command, "intent": "fixit"}},
    )
    r.raise_for_status()
    return r.json()["data"]
```

### Resume or cancel

```python
# After your own fixit commands left the robot in a good state:
requests.post(
    f"{ROBOT}/runs/{run_id}/actions",
    json={"data": {"actionType": "resume-from-recovery"}},
)

# If you did NOT send fixit commands and want the engine to treat the
# failure as a false positive (e.g. tip actually was picked up):
requests.post(
    f"{ROBOT}/runs/{run_id}/actions",
    json={"data": {"actionType": "resume-from-recovery-assuming-false-positive"}},
)

# Cancel the run
requests.post(
    f"{ROBOT}/runs/{run_id}/actions",
    json={"data": {"actionType": "stop"}},
)
```

**Do not mix** custom fixit commands with
`resume-from-recovery-assuming-false-positive` — they can fight each other.
Prefer `resume-from-recovery` after you posted fixits.

Resume fails if fixit commands are still queued — wait for them to complete.

## Rules of thumb

- Always set `"intent": "fixit"`. Without it, enqueue may be rejected in recovery.
- Use **runtime IDs** from the run (`labwareId`, `pipetteId`, `moduleId`), not load names.
- Prefer the same command shapes the App uses — see [reference-commands.md](reference-commands.md).
- Door open → status becomes `awaiting-recovery-blocked-by-open-door`; after close, may need `play` before more motion.
- Unsafe (`unsafe/...`) commands bypass normal safety assumptions; use only for recovery.

## Source of truth in this repo

| What | Where |
| --- | --- |
| Commands the App actually posts | `app/src/organisms/ErrorRecoveryFlows/hooks/useRecoveryCommands.ts` |
| HTTP enqueue endpoint | `robot-server/robot_server/runs/router/commands_router.py` |
| Resume / stop actions | `robot-server/robot_server/runs/action_models.py` |
| `moveLabware` strategies | `api/src/opentrons/protocol_engine/types/labware_movement.py` |
| Unsafe command implementations | `api/src/opentrons/protocol_engine/commands/unsafe/` |

When unsure of params, read the App helpers first, then the matching PE command model under `api/src/opentrons/protocol_engine/commands/`.

## Additional resources

- Full command catalog and examples: [reference-commands.md](reference-commands.md)
