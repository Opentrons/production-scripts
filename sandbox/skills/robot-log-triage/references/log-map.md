# Log map — what each file is for

Collected by `robot_logs.get_logs()` into a zip named like
`{robot}_{date}_{api_version}_logs.zip`.

| File | Typical size | Format | Use for |
|---|---|---|---|
| `run_log.json` | KB–MB | JSON run document | Failed commands, `errors[]`, protocol id, pipettes |
| `error.jpg` | ~100KB–few MB | JPEG deck still | Physical state at failure; often beside sandbox CWD — see [error-image.md](error-image.md) |
| `protocol.py` (or other provided `.py`) | small–medium | Python Protocol API | Manually placed source for this run — see [protocol.md](protocol.md) |
| `odd_console.log` | 100KB–1MB | CSV `timestamp,level,message` | UI-named error kinds (`error kind <NAME>`, …) |
| `api.log` | 1–2MB | syslog-style text | Tracebacks, `ERROR_RECOVERY`, engine exceptions |
| `touchscreen.log` | 1–2MB | syslog-style text | App/Sentry mirrors of UI errors |
| `serial.log` | multi-MB | syslog + CAN payloads | Firmware `error_code` at a known time |
| `server.log` | ~1MB | uvicorn access/SQL | HTTP status around the failure |
| `calibration.json` | small | JSON | Instruments/modules/deck offsets |
| `VERSION.json` | small | JSON | Image / build identity (SSH; may be missing) |
| `weston.log` | varies | journalctl | Display compositor (SSH; may be missing) |

## `run_log.json` shape (high-signal fields)

```text
status, ok, hasEverEnteredErrorRecovery
errors[]                          # run-level errors
commands[]                        # may be empty if wrong/idle run captured
commands[].commandType|status|error|params|startedAt|completedAt
protocol.metadata / protocolId
left / right                      # pipette serials
robot_name, API_Version, run_id
```

Do not iterate every successful command. Filter to `status=="failed"` or
`error != null`.

## Text log line shape

```text
Mon DD HH:MM:SS.ffffff <host> <service>[pid]: <message>
```

Examples:

- `opentrons-api[...]` → protocol / hardware control (`api.log`)
- `uvicorn[...]` → robot-server HTTP (`server.log`)
- `opentrons-robot-app.sh[...]` → Electron app (`touchscreen.log`)

## Cross-file correlation

1. Get wall time from ODD / `odd_console` / `ERROR_RECOVERY` (or exception) in `api.log`.
2. Search other files with a short time prefix from that hit (e.g. `Mon DD HH:MM`).
3. Only then open `serial.log` at that prefix.
