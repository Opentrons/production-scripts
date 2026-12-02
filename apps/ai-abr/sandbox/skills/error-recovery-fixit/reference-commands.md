# Error Recovery — Command Reference

Commands the App posts during recovery (`useRecoveryCommands.ts`), plus related
protocol-engine commands useful from a REPL. All client-posted recovery motion
should use `"intent": "fixit"`.

## Run actions (not commands)

`POST /runs/{runId}/actions` with body `{"data": {"actionType": "..."}}`.

| `actionType` | When to use |
| --- | --- |
| `resume-from-recovery` | After you sent fixit commands and left state good enough to continue |
| `resume-from-recovery-assuming-false-positive` | No custom fixits; tell engine the failed command actually succeeded |
| `stop` | Cancel the run |
| `play` | Resume after door-close pause (`awaiting-recovery-paused`) |
| `pause` | Pause (normal run control) |

## Homing

```json
{ "commandType": "home", "intent": "fixit", "params": {} }
```

| Variant | `params` | Use |
| --- | --- | --- |
| Home all | `{}` | Full home |
| Pipette Z only | `{"axes": ["leftZ", "rightZ"]}` | Clear pipettes upward |
| Except plungers | `{"axes": ["extensionJaw", "extensionZ", "leftZ", "rightZ", "x", "y"]}` | Post-gripper-stall recovery home |

## Gripper

### Release jaws

```json
{
  "commandType": "unsafe/ungripLabware",
  "intent": "fixit",
  "params": {}
}
```

Homes the gripper jaw axis so labware can be removed by hand.

### Update position estimators (after stall/collision)

```json
{
  "commandType": "unsafe/updatePositionEstimators",
  "intent": "fixit",
  "params": { "axes": ["x", "y", "extensionZ"] }
}
```

Often followed by `home` (except plungers) after a gripper stall.

### Place labware still held mid-move

When a gripper move was interrupted (e.g. e-stop) and the gripper may still be
holding labware:

```json
{
  "commandType": "unsafe/placeLabware",
  "intent": "fixit",
  "params": {
    "labwareURI": "opentrons/opentrons_flex_96_tiprack_50ul/1",
    "location": { "slotName": "C2" }
  }
}
```

Uses labware **URI** + destination, not a source location. See
`api/.../commands/unsafe/unsafe_place_labware.py`.

### Move labware with or without gripper

```json
{
  "commandType": "moveLabware",
  "intent": "fixit",
  "params": {
    "labwareId": "<runtime-labware-id>",
    "newLocation": { "slotName": "C2" },
    "strategy": "usingGripper"
  }
}
```

| `strategy` | Behavior |
| --- | --- |
| `usingGripper` | Robot gripper performs the move |
| `manualMoveWithoutPause` | Update engine location only; user already moved it (App skip path) |
| `manualMoveWithPause` | Pause for user to move, then continue |

`newLocation` shapes (same as normal PE):

```json
{ "slotName": "C2" }
{ "moduleId": "<module-id>" }
{ "labwareId": "<adapter-or-parent-id>" }
{ "addressableAreaName": "movableTrashA3" }
```

**App note:** built-in recovery skip uses `manualMoveWithoutPause`, not the
gripper. Use `usingGripper` deliberately when you want the robot to move it.

## Tips / pipettes

### Pick up tip (recovery)

```json
{
  "commandType": "pickUpTip",
  "intent": "fixit",
  "params": {
    "pipetteId": "<pipette-id>",
    "labwareId": "<tiprack-id>",
    "wellName": "A1"
  }
}
```

### Retry prep for in-place failures

For failed `aspirateInPlace` / `dispenseInPlace` / etc. with overpressure or tip
physically attached, App may first:

```json
{
  "commandType": "moveToCoordinates",
  "intent": "fixit",
  "params": {
    "pipetteId": "<pipette-id>",
    "coordinates": { "x": 0, "y": 0, "z": 0 }
  }
}
```

Coordinates come from `error.errorInfo.retryLocation` on the failed command.

### Liquid probe prep (while-tracking retries)

```json
{
  "commandType": "liquidProbe",
  "intent": "fixit",
  "params": {
    "pipetteId": "<pipette-id>",
    "labwareId": "<labware-id>",
    "wellName": "A1",
    "wellLocation": {
      "origin": "top",
      "offset": { "x": 0, "y": 0, "z": 2 }
    }
  }
}
```

### Retry the failed command itself

Re-post the same `commandType` + `params` as the failed command (with
`"intent": "fixit"`). Optionally pass `failedCommandId` as a query param on
`POST .../commands`.

## Flex Stacker

All need `moduleId` from the run.

| Goal | Command |
| --- | --- |
| Open latch | `unsafe/flexStacker/openLatch` |
| Close latch | `unsafe/flexStacker/closeLatch` |
| Prepare / home shuttle | `unsafe/flexStacker/prepareShuttle` |
| Manual retrieve (user placed labware on shuttle) | `unsafe/flexStacker/manualRetrieve` |
| Manual store | `flexStacker/store` with `"strategy": "manual"` |

Example:

```json
{
  "commandType": "unsafe/flexStacker/prepareShuttle",
  "intent": "fixit",
  "params": { "moduleId": "<stacker-module-id>" }
}
```

```json
{
  "commandType": "flexStacker/store",
  "intent": "fixit",
  "params": { "moduleId": "<stacker-module-id>", "strategy": "manual" }
}
```

## Other unsafe commands (PE)

Available under `api/.../commands/unsafe/` — use only when you understand the
risk:

| `commandType` | Purpose |
| --- | --- |
| `unsafe/engageAxes` | Re-engage disabled axes |
| `unsafe/blowOutInPlace` | Blow out without normal preconditions |
| `unsafe/dropTipInPlace` | Drop tip without normal preconditions |

## Example: gripper move during recovery

```python
import requests

ROBOT = "http://<robot-ip>:31950"
run_id = "<run-id>"

run = requests.get(f"{ROBOT}/runs/{run_id}").json()["data"]
tiprack = next(lw for lw in run["labware"] if "tiprack" in lw["loadName"])

# Optional: free jaws / clear stall state first
for cmd in [
    {"commandType": "unsafe/ungripLabware", "params": {}},
    {
        "commandType": "unsafe/updatePositionEstimators",
        "params": {"axes": ["x", "y", "extensionZ"]},
    },
    {
        "commandType": "home",
        "params": {
            "axes": ["extensionJaw", "extensionZ", "leftZ", "rightZ", "x", "y"]
        },
    },
]:
    requests.post(
        f"{ROBOT}/runs/{run_id}/commands",
        params={"waitUntilComplete": "true"},
        json={"data": {**cmd, "intent": "fixit"}},
    ).raise_for_status()

# Gripper-move labware to C2
requests.post(
    f"{ROBOT}/runs/{run_id}/commands",
    params={"waitUntilComplete": "true"},
    json={
        "data": {
            "commandType": "moveLabware",
            "intent": "fixit",
            "params": {
                "labwareId": tiprack["id"],
                "newLocation": {"slotName": "C2"},
                "strategy": "usingGripper",
            },
        }
    },
).raise_for_status()

requests.post(
    f"{ROBOT}/runs/{run_id}/actions",
    json={"data": {"actionType": "resume-from-recovery"}},
).raise_for_status()
```

## Looking up IDs

```python
run = requests.get(f"{ROBOT}/runs/{run_id}").json()["data"]
run["labware"]   # id, loadName, location, definitionUri, ...
run["pipettes"]  # id, pipetteName, mount, ...
run["modules"]   # id, model, location, ...
run["status"]

# Failed / recovery-target command
cmds = requests.get(
    f"{ROBOT}/runs/{run_id}/commands",
    params={"pageLength": 100, "includeFixitCommands": "true"},
).json()["data"]
failed = next(c for c in reversed(cmds) if c.get("error"))
```

Also check `GET /runs/{runId}` / current-command endpoints for the recovery
target pointer when available.

## Keeping this skill current

Update when:

- `useRecoveryCommands.ts` adds/changes recovery helpers
- New `unsafe/...` commands land under `protocol_engine/commands/unsafe/`
- Resume action semantics change in `action_models.py`
