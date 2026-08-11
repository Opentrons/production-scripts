# Noise vs signal

## Ignore by default (high volume, low value)

| Pattern | Why |
|---|---|
| `error_code=...stop_requested` | Normal cancel/home chatter; can appear hundreds of times |
| `Failed to load resource` / HTTP `403`/`404` in `odd_console` | Common UI asset/API misses; rarely the run failure |
| `speed ... decreased by` / `Skipping move block` | Motion planner noise |
| uvicorn `GET /health` `200` | Heartbeats |
| `systemUpdate/... fetch release manifest` | Background update checks |

`rg -v 'stop_requested'` on `api.log` / `serial.log` before reading hits.

## High-signal patterns

| Pattern | Meaning |
|---|---|
| `StatusBarState.ERROR_RECOVERY` | Robot entered error recovery UI |
| `Exception raised by protocol` | Start of a protocol/engine traceback block |
| `ProtocolCommandFailedError` / `ExceptionInProtocolError` | Engine wrapped failure (note protocol line number) |
| `error_code=...collision_detected` | Hardware collision (severity ≠ `stop_requested`) |
| `overpressure` / `OVERPRESSURE` | Pipette pressure fault |
| `TIP_NOT_DETECTED` / tip presence / `detach tip called with no tip` | Tip pickup/presence path |
| `useFailedLabwareUtils: ... error kind X` | UI naming the error kind (odd/touchscreen) |
| `Sentry ... TIP_NOT_DETECTED` / `GENERAL_ERROR` | App-side confirmation |
| `severity=...unrecoverable` | Firmware rated the fault serious |

## Severity field cheat sheet (firmware ErrorMessage)

- `warning` + `stop_requested` → usually ignore
- `unrecoverable` + `collision_detected` / similar → real hardware fault
- Pair with nearby `Exception raised by protocol` when present

## Suggested first rg

```bash
rg -n 'ERROR_RECOVERY|Exception raised by protocol|ProtocolCommandFailedError|ExceptionInProtocolError|collision_detected|overpressure|TIP_NOT|TipNot|error kind' \
  api.log odd_console.log touchscreen.log \
  | rg -v 'stop_requested' \
  | tail -80
```
