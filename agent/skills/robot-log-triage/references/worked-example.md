# Worked example — DVT10 bundle (2026-08-11)

Source zip: `examples/DVT10_2026-08-11_9.1.2-alpha.8_logs.zip`
(robot `DVT10`, API `9.1.2-alpha.8`).

This is how to triage **without** loading multi-MB files.

## Inventory (sizes matter)

| File | Lines (approx) | Note |
|---|---|---|
| `api.log` | ~8k | Primary engine log |
| `serial.log` | ~22k | Do not open first |
| `touchscreen.log` | ~10k | Sentry echoes |
| `odd_console.log` | ~2.4k | CSV UI console |
| `server.log` | ~11k | HTTP |
| `run_log.json` | ~100 | This pull was `status: idle`, `commands: []` |

Lesson: **`run_log.json` can miss the failed run** if the robot’s “latest” run
is idle. Still start there; when empty, jump to odd/api.

## Pass 1 — summarizer / odd console

High-signal UI lines (many repeats of the same kind — take the first/last, not
all):

```text
useFailedLabwareUtils: ... error kind GENERAL_ERROR
useFailedLabwareUtils: ... error kind TIP_NOT_DETECTED   # dominant
```

Ignore piles of `Failed to load resource` 403/404.

## Pass 2 — api.log filtered

```bash
rg -n 'ERROR_RECOVERY|Exception raised by protocol|collision_detected|TIP_NOT|detach tip' api.log | rg -v stop_requested
```

Representative hits from this bundle:

```text
8023: ... Setting status bar state to StatusBarState.ERROR_RECOVERY
7592: ... error_code=...collision_detected  (severity=unrecoverable)
8085: ... Exception raised by protocol
8157: ... ExceptionInProtocolError: RunStoppedError [line 42]: ...
... detach tip called with no tip
```

Expand only around `8023` / `8085` (~80 lines), not the whole file.

## Pass 3 — correlate touchscreen

```text
Sentry ... useFailedLabwareUtils: ... GENERAL_ERROR
Sentry ... useFailedLabwareUtils: ... TIP_NOT_DETECTED
```

Same story as odd console → confidence without more files.

## Verdict (example write-up)

```text
Error kind: TIP_NOT_DETECTED (also GENERAL_ERROR / ERROR_RECOVERY)
When: ~Aug 11 13:53:59 (ERROR_RECOVERY) and repeated UI TIP_NOT_DETECTED
Evidence:
  - odd_console/touchscreen: error kind TIP_NOT_DETECTED
  - api.log: StatusBarState.ERROR_RECOVERY; later RunStopped/cancel noise
  - run_log: idle / no commands (not the failing run)
Likely next action: on ODD, follow tip-not-detected recovery (re-seat tips /
retry pickup); do not mine serial.log unless pickup still fails after recovery.
```

## What not to do on this bundle

- Paste 800+ `stop_requested` lines from `api.log`/`serial.log`.
- Full-read `serial.log` (22k lines) looking for “error”.
- Assume `run_log.json` alone is enough when `commands` is empty.
