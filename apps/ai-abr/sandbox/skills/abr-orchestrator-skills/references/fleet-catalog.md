# Fleet catalog

Source of truth: the driver files in `protocol_runs/` and `ROBOTS` in
`abr_runner/runner.py`. If `list_scripts` or a driver file disagrees with this
table, the live data wins. Say so.

| script_id | Robot IP | Forward protocol | Reverse protocol |
|---|---|---|---|
| `abr1` | 10.14.19.116 | Simple Normalize Long with LPD and Single Tip | Reverse Simple Normalize Long with LPD and Single Tip |
| `abr2` | 10.14.19.173 | PCR Protocol with TC Auto Sealing Lid | Reverse BMS PCR Protocol |
| `abr4` | 10.14.19.66 | Illumina DNA Enrichment v4 with TC Auto Sealing Lid | Reverse Illumina DNA Enrichment |
| `abr5` | 10.14.19.67 | MiSeq Library Preparation Protocol | Reverse MiSeq Library Preparation |
| `abr6` | 10.14.19.114 | Olink Target 96/ 48 v3 Deck Safe | Reverse Olink Target 96/48 v3 Deck |
| `abr7` | 10.14.19.71 | Omega HDQ DNA Extraction: Bacteria | Reverse Omega HDQ DNA Extraction Reset |
| `abr9` | 10.14.19.68 | Thermo MagMax RNA Extraction: Cells Multi-Channel + Plate Reader NOABRFOLDER | Reverse Thermo MagMax RNA Extraction: Cells Multi-Channel |
| `abr10` | 10.14.19.73 | Flex ZymoBIOMICS Magbead DNA Extraction: Cells | Reverse Flex ZymoBIOMICS Magbead DNA Extraction: Cells |
| `abr14` | 10.14.19.111 | Minipreps with 96-Channel Pipette (Return Tips) - Short Collar | Reverse of the same name |
| `dvt10` | 10.14.19.113 | ABR14 fill column A1 | ABR14 empty column A1 |

## Behaviors that change answers

- Every driver runs the same loop (`utils/soak.py`). Completed: a summary is
  written in a background thread, and can still be writing when the next
  protocol starts. Failed or canceled: the Jira agent files a bug and the loop
  continues. Paused in error recovery: the run is ticketed, then the driver
  stops with `RecoveryPause` and the run stays paused on the robot for a
  person. That registry run ending is by design, not a new bug.
- A display the dashboard agents cannot get home stops the driver with
  `DashboardError`; that also needs a person.
- `abr11`, `abr12`, `abr13` (10.14.19.74, .69, .72), `abr8`, and `Ultima` are
  in the fleet with no driver script.
- The robot's own name (`robot_name` in `run_log.json`, `Robot` in summaries)
  is not the `script_id`. Known: `abr6` → `DVT2ABR6`; `dvt10` → `DVT10`.
  Match logs to a driver by protocol name and time, not by name alone.

## Protocol names in summary files

Summary filenames use the protocol name with `/ \ : * ? " < > |` replaced by
spaces, then the local date and time:
`<protocol> YYYY-MM-DD HH-MM-SS.md` (a `-2`, `-3` suffix on collisions).
For example, `Olink Target 96/ 48 v3 Deck Safe` becomes
`Olink Target 96 48 v3 Deck Safe 2026-10-05 12-02-15.md`. Match on a
distinctive word (`Olink`, `MiSeq`, `Minipreps`) rather than the full name.
