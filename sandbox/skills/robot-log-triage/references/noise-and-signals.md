# Noise vs signal (generic)

Patterns below apply across robots and software versions. Concrete **error
kinds** (`TIP_NOT_DETECTED`, `OVERPRESSURE`, stall codes, module faults, …)
change per incident — treat named examples as illustrations of *where* signal
shows up, not a checklist of expected failures.

## Ignore by default (high volume, low value)

| Pattern | Why |
|---|---|
| `error_code=...stop_requested` | Normal cancel/home chatter; often hundreds of lines |
| `Failed to load resource` / HTTP `403`/`404` in `odd_console` | Common UI asset/API misses; rarely the run failure |
| `speed ... decreased by` / `Skipping move block` | Motion planner noise |
| uvicorn `GET /health` `200` | Heartbeats |
| `systemUpdate/... fetch release manifest` | Background update checks |
| `enable_error_recovery_camera` (feature flag spam) | Not an error event |

Always `grep -v 'stop_requested'` on `api.log` / `serial.log` before reading hits.

## High-signal pattern *classes*

| Class | What to look for | Notes |
|---|---|---|
| Recovery / UI state | `StatusBarState.ERROR_RECOVERY` | Entered error-recovery UX |
| Engine traceback | `Exception raised by protocol`, `ProtocolCommandFailedError`, `ExceptionInProtocolError` | Capture exception type + protocol line |
| Firmware fault | `error_code=ErrorCodeField(value=…)` with severity `unrecoverable` (and value ≠ `stop_requested`) | Code name is incident-specific |
| UI-named kind | `error kind <NAME>`, Sentry “Captured error event …” | `<NAME>` varies; tally uniques |
| Run JSON | `commands` with `status=="failed"` or non-null `error` | Prefer over text when populated |
| HTTP | `422` / `500` on run/command routes in `server.log` | Secondary confirmation |

Illustrative firmware/UI names you *might* see (non-exhaustive): collision,
overpressure, tip presence / tip-not-detected, stall, door open, module
communication — or entirely different codes. **Derive from the current files.**

## Severity cheat sheet (firmware ErrorMessage)

- `warning` + `stop_requested` → usually ignore
- `unrecoverable` + any other `error_code` → treat as real hardware/firmware fault
- Correlate with a nearby engine traceback when both exist

## Suggested first grep (kind-agnostic)

```bash
grep -nE 'ERROR_RECOVERY|Exception raised by protocol|ProtocolCommandFailedError|ExceptionInProtocolError|error kind |command\.[A-Z_]+:|error_code=ErrorCodeField\(value=' \
  api.log odd_console.log touchscreen.log \
  | grep -v 'stop_requested' \
  | tail -80
```

Then expand one window; do not broaden the search until that window is understood.
