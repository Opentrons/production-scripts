# Fleet catalog

Source of truth: the driver files in `protocol_runs/` (summarized in
`docs/orchestrator/CURRENT_STATE.md`). The robot IPs match `robots.py`. If
`list_scripts` or a driver file disagrees with this table, the live data wins.
Say so.

| script_id | Robot IP | Forward protocol | Reverse protocol | After an error | Summary written |
|---|---|---|---|---|---|
| `abr1` | 10.14.19.116 | Simple Normalize Long with LPD and Single Tip | Reverse Simple Normalize Long with LPD and Single Tip | Jira, continue | On success |
| `abr2` | 10.14.19.173 | PCR Protocol with TC Auto Sealing Lid | Reverse BMS PCR Protocol | Jira, continue | On success |
| `abr4` | 10.14.19.66 | Illumina DNA Enrichment v4 with TC Auto Sealing Lid | Reverse Illumina DNA Enrichment | Jira, continue | On success |
| `abr5` | 10.14.19.67 | MiSeq Library Preparation Protocol | Reverse MiSeq Library Preparation | Jira, continue | On success |
| `abr6` | 10.14.19.114 | Olink Target 96/ 48 v3 Deck Safe | Reverse Olink Target 96/48 v3 Deck | Jira, continue | On success |
| `abr7` | 10.14.19.71 | Omega HDQ DNA Extraction: Bacteria | Reverse Omega HDQ DNA Extraction Reset | Jira, continue | On success |
| `abr9` | 10.14.19.68 | Thermo MagMax RNA Extraction: Cells Multi-Channel + Plate Reader NOABRFOLDER | Reverse Thermo MagMax RNA Extraction: Cells Multi-Channel | Jira, then **driver stops** | On success |
| `abr10` | 10.14.19.73 | Flex ZymoBIOMICS Magbead DNA Extraction: Cells | Reverse Flex ZymoBIOMICS Magbead DNA Extraction: Cells | Jira, then **asks on stdin** | On success |
| `abr14` | 10.14.19.111 | Minipreps with 96-Channel Pipette (Return Tips) - Short Collar | Reverse of the same name | Jira, then **asks on stdin** | After every outcome |
| `dvt10` | 10.14.19.113 | ABR14 fill column A1 | ABR14 empty column A1 | Jira, continue | On success |

## Behaviors that change answers

- Every driver has its own robot. `abr11`, `abr12`, `abr13` (10.14.19.74,
  .69, .72), `abr8`, and `Ultima` are in the fleet with no driver script.
- **`abr9`** files Jira and then stops the driver on purpose. A `failed`
  registry run for `abr9` usually means "a protocol errored and the driver
  stopped by design". Its outcome wait is 10 minutes; that timeout raises
  without filing Jira, so an `abr9` failure with no Jira line may need a
  ticket (see `ticket-filing`).
- **`abr10` and `abr14`** call `input("Continue [y/n]?")` after filing Jira.
  Under the systemd runner there is no interactive stdin, so the prompt ends
  the driver. Expect it to stop right after its Jira line. Report that as
  "stopped after an error (prompt could not be answered)", not as a new bug.
- **`abr14`** starts by waiting for a run already in progress on the robot.
  Starting it when the robot is idle can sit at that first wait.
- Every driver except `abr14` needs the robot's touchscreen on the protocols
  list (no modal, no run in progress) when it starts.
- Summaries run in a background thread after a completed protocol. A summary
  can still be writing when the next protocol starts.
- The robot's own name (`robot_name` in `run_log.json`, `Robot` in summaries)
  is not the `script_id`. Known: `abr6` → `DVT2ABR6`; `dvt10` → `DVT10`.
  Match logs to a driver by protocol name and time, not by name alone.
- `abr3` and `abr8` appear in `robots.py` but have no driver.

## Protocol names in summary files

Summary filenames use the protocol name with `/ \ : * ? " < > |` replaced by
spaces, then the local date and time:
`<protocol> YYYY-MM-DD HH-MM-SS.md` (a `-2`, `-3` suffix on collisions).
For example, `Olink Target 96/ 48 v3 Deck Safe` becomes
`Olink Target 96 48 v3 Deck Safe 2026-10-05 12-02-15.md`. Match on a
distinctive word (`Olink`, `MiSeq`, `Minipreps`) rather than the full name.
