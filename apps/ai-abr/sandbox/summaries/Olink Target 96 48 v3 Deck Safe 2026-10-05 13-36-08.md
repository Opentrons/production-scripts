# Run Summary: Olink Target 96/ 48 v3 Deck Safe

## Run
| Field | Value |
|---|---|
| Protocol | Olink Target 96/ 48 v3 Deck Safe; author Zachary Galluzzo |
| Protocol ID | dae1da63-9cbb-42fe-8ae9-3183a56c850d |
| Run ID | f13fa045-2b64-46fc-98d2-61961db272e2 |
| Status | succeeded |
| ODD summary | unknown; no matching summary header was found in `odd_console.log` |
| Robot | DVT2ABR6 |
| Software | 10.0.0 |

## Intent
The authoritative `protocol_intent.json` identifies a Python protocol using a left `p1000_96` pipette. Its deck setup includes filter-tip racks at A1, B3, B4, D2, A4, and C4, a tip-rack adapter at A3, PCR plates at B1, D1, C1, and C3, and a Bio-Rad 384-well plate at C2. The intent also records the main protocol file `6_Olink_Target_48-96.py` and custom labware `opentrons_24_tuberack_500ul.json`.

## What Happened
All 640 recorded commands succeeded, including setup, liquid handling, nozzle-layout changes, and tip-state updates. The run reached `succeeded` without run-level errors and never entered error recovery. The run log’s claimed labware locations match the authoritative intent locations where both specify a slot or addressable area; physical observation is unavailable because no `error.jpg` was present.

## Timing
| Field | Value |
|---|---|
| Started | 2026-10-05T16:43:18.002017Z |
| Completed | 2026-10-05T17:36:08.128111Z |
| Duration | 0h 52m 50s over 640 commands |
| Setup gap | 2026-10-05T16:42:49.310675Z → 2026-10-05T16:43:18.002017Z; 0h 0m 29s |

### Idle gaps
- none; the largest command-to-command gap was approximately 0.34 seconds between setup commands.

## Errors
### Run-level errors (0)
- none

### Warnings (0)
- none during the run window. `odd_console.log` contains 8 LPC warnings, but all are timestamped before the run began and state that no primary pipette could be determined.

### Error recovery
`false` — the run did not enter error recovery; no trigger or resolution applies.

### Filtered noise
257 known-benign rows were filtered from the available logs: 203 `Failed to load resource` rows in `odd_console.log` and 54 `stop_requested` firmware-warning rows in `api.log`. These were not treated as run errors.

## Artifacts
The primary `run_log.json`, `protocol_intent.json`, `odd_console.log`, `api.log`, `calibration.json`, and `VERSION.json` artifacts are present. No `error.jpg` was available, so physical deck observation cannot be established. The local `protocol/fill_column_a1.py` is a stale working copy with different protocol metadata and loads; intent was taken from `protocol_intent.json` and the executed run log instead.

## Verdict
clean completion

## Follow-up
none