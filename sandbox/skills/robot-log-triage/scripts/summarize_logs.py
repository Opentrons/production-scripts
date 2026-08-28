#!/usr/bin/env python3
"""Summarize an Opentrons robot log directory without dumping full files.

Usage:
    python3 summarize_logs.py <log-dir>

Prints file inventory, run_log highlights, and filtered signal hits from text
logs. Designed for agent triage — keep stdout small.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Iterable, List, Tuple

SIGNAL_RE = re.compile(
    # Structural / kind-agnostic (prefer these)
    r"StatusBarState\.ERROR_RECOVERY|Exception raised by protocol|"
    r"ProtocolCommandFailedError|ExceptionInProtocolError|"
    r"error kind [A-Z0-9_]+|"
    r"severity=ErrorSeverityField\(value=unrecoverable\)|"
    r"error_code=ErrorCodeField\(value=(?!stop_requested)|"
    r"\bGENERAL_ERROR\b|"
    # Common concrete codes (non-exhaustive — other codes still match via error_code / error kind)
    r"collision_detected|overpressure_error|OVERPRESSURE|"
    r"TIP_NOT_DETECTED|TipNotDetected|tip presence|"
    r"detach tip called with no tip|stall detected",
    re.I,
)
NOISE_RE = re.compile(
    r"stop_requested|Failed to load resource|status code 40[34]|"
    r"enable_error_recovery_camera|AddLinearMoveRequestPayload"
)
# serial.log: only serious firmware faults (skip routine error_message + stop_requested)
SERIAL_SIGNAL_RE = re.compile(
    r"collision_detected|overpressure|unrecoverable|"
    r"error_code=ErrorCodeField\(value=(?!stop_requested)[a-z0-9_]+\)|"
    r"stall detected",
    re.I,
)

TEXT_LOGS = (
    "odd_console.log",
    "api.log",
    "touchscreen.log",
    "server.log",
    "serial.log",
)


def _size(p: Path) -> str:
    n = p.stat().st_size
    if n >= 1_048_576:
        return f"{n / 1_048_576:.1f}M"
    if n >= 1024:
        return f"{n / 1024:.0f}K"
    return f"{n}B"


def _slot_from_location(location: object) -> str:
    if isinstance(location, dict):
        slot = location.get("slotName") or location.get("addressableAreaName")
        if slot:
            return str(slot)
        return json.dumps(location, default=str)[:80]
    if location is None:
        return "?"
    return str(location)


def summarize_run_log(path: Path) -> None:
    print(f"\n== {path.name} ==")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"  failed to parse: {e}")
        return

    errors = data.get("errors") or []
    commands = data.get("commands") or []
    failed = [
        c
        for c in commands
        if c.get("status") == "failed" or c.get("error") is not None
    ]
    proto = data.get("protocol") or {}
    meta = proto.get("metadata") if isinstance(proto, dict) else None
    labware = data.get("labware") or []
    labware_by_id = {
        lw.get("id"): lw for lw in labware if isinstance(lw, dict) and lw.get("id")
    }

    print(f"  status: {data.get('status')}  ok: {data.get('ok')}")
    print(f"  hasEverEnteredErrorRecovery: {data.get('hasEverEnteredErrorRecovery')}")
    print(f"  run_id: {data.get('run_id') or data.get('id')}")
    print(f"  robot: {data.get('robot_name')}  API: {data.get('API_Version')}")
    print(f"  commands: {len(commands)}  failed/errored: {len(failed)}")
    print(f"  run.errors: {len(errors)}")
    if meta:
        print(f"  protocol.metadata: {json.dumps(meta, default=str)[:240]}")
    elif data.get("protocolId"):
        print(f"  protocolId: {data.get('protocolId')}")

    print("  claimed labware:")
    if not labware:
        print("    (none)")
    for lw in labware:
        if not isinstance(lw, dict):
            continue
        print(
            f"    {lw.get('loadName')} @ {_slot_from_location(lw.get('location'))}"
        )

    loads = [
        c
        for c in commands
        if str(c.get("commandType") or "").startswith("load")
    ]
    if loads:
        print("  load commands:")
        for cmd in loads[:20]:
            params = cmd.get("params") or {}
            name = (
                params.get("loadName")
                or params.get("pipetteName")
                or params.get("moduleType")
                or "?"
            )
            slot = _slot_from_location(params.get("location"))
            print(
                f"    {cmd.get('commandType')} {name} slot={slot} "
                f"status={cmd.get('status')}"
            )

    for i, err in enumerate(errors[:5]):
        print(f"  error[{i}]: {json.dumps(err, default=str)[:400]}")

    for i, cmd in enumerate(failed[:8]):
        params = cmd.get("params") or {}
        labware_id = params.get("labwareId")
        resolved = labware_by_id.get(labware_id) if labware_id else None
        slim = {
            "commandType": cmd.get("commandType"),
            "status": cmd.get("status"),
            "wellName": params.get("wellName"),
            "labwareId": labware_id,
        }
        if resolved:
            slim["labwareLoadName"] = resolved.get("loadName")
            slim["labwareSlot"] = _slot_from_location(resolved.get("location"))
        slim["error"] = cmd.get("error")
        slim["startedAt"] = cmd.get("startedAt")
        slim["completedAt"] = cmd.get("completedAt")
        print(f"  failed[{i}]: {json.dumps(slim, default=str)[:500]}")

    if not commands and data.get("status") in (None, "idle", "stopped"):
        print(
            "  note: empty/idle run_log — use odd_console/api.log timestamps next"
        )


def _iter_lines(path: Path) -> Iterable[str]:
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            yield line.rstrip("\n")


def scan_text_log(
    path: Path, max_hits: int = 25, *, serial: bool = False
) -> Tuple[List[str], Counter]:
    hits: List[str] = []
    kinds: Counter = Counter()
    kind_samples = 0
    pattern = SERIAL_SIGNAL_RE if serial else SIGNAL_RE
    for lineno, line in enumerate(_iter_lines(path), start=1):
        if NOISE_RE.search(line):
            continue
        if not pattern.search(line):
            continue
        m = re.search(r"error kind ([A-Z0-9_]+)", line)
        if m:
            kinds[m.group(1)] += 1
            # Cap repetitive UI kind lines — counts already capture volume.
            if kind_samples >= 3:
                continue
            kind_samples += 1
        elif "TIP_NOT_DETECTED" in line:
            kinds["TIP_NOT_DETECTED"] += 1
            if kind_samples >= 3:
                continue
            kind_samples += 1
        if len(hits) < max_hits:
            snippet = line if len(line) <= 240 else line[:237] + "..."
            hits.append(f"  {lineno}: {snippet}")
    return hits, kinds


def summarize_odd_csv(path: Path) -> None:
    """Extra rollup for odd_console ERROR levels."""
    levels: Counter = Counter()
    kinds: Counter = Counter()
    try:
        with path.open(encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                level = (row.get("level") or "").upper()
                levels[level] += 1
                msg = row.get("message") or ""
                if NOISE_RE.search(msg):
                    continue
                m = re.search(r"error kind ([A-Z0-9_]+)", msg)
                if m:
                    kinds[m.group(1)] += 1
                elif "TIP_NOT_DETECTED" in msg:
                    kinds["TIP_NOT_DETECTED"] += 1
    except Exception as e:
        print(f"  odd csv parse note: {e}")
        return
    print(f"  levels: {dict(levels)}")
    if kinds:
        print(f"  error-kind counts: {dict(kinds.most_common(10))}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "log_dir",
        type=Path,
        help="Directory containing extracted robot logs",
    )
    parser.add_argument(
        "--max-hits",
        type=int,
        default=20,
        help="Max raw signal lines to print per file (default 20)",
    )
    args = parser.parse_args()
    root: Path = args.log_dir
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 1

    files = sorted(p for p in root.iterdir() if p.is_file())
    print(f"== inventory: {root} ==")
    if not files:
        print("  (empty)")
        return 1
    for p in files:
        print(f"  {_size(p):>6}  {p.name}")

    # Camera still is often downloaded beside the sandbox CWD, not inside the zip.
    image_candidates = [
        root / "error.jpg",
        root.parent / "error.jpg",
        root.parent.parent / "error.jpg",
        Path.cwd() / "error.jpg",
    ]
    seen: set[Path] = set()
    found_image = False
    print("\n== error camera ==")
    for cand in image_candidates:
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved in seen or not cand.is_file():
            continue
        seen.add(resolved)
        print(f"  {_size(cand):>6}  {cand}  ← open/read this image (see references/error-image.md)")
        found_image = True
    if not found_image:
        print("  (no error.jpg found under log dir / parents / cwd — continue with logs only)")

    protocol_candidates = [
        root / "protocol.py",
        root.parent / "protocol.py",
        root.parent.parent / "protocol.py",
        Path.cwd() / "protocol.py",
    ]
    search_dirs: list[Path] = []
    for d in (root, root.parent, root.parent.parent, Path.cwd()):
        if d not in search_dirs:
            search_dirs.append(d)
    skip_dir_names = {"logs", "skills", ".agents", "__pycache__", ".tmp", "Library"}
    for d in search_dirs:
        if not d.is_dir() or d.name in skip_dir_names:
            continue
        protocol_candidates.append(d / "protocol.py")
        protocol_candidates.extend(sorted(d.glob("*.py")))
        proto_subdir = d / "protocol"
        if proto_subdir.is_dir():
            protocol_candidates.extend(sorted(proto_subdir.glob("*.py")))
    skip_names = {
        "summarize_logs.py",
        "validate.py",
        "odd_helpers.py",
        "run_playwright.py",
        "analysis.py",
        "agent_setup.py",
        "main.py",
        "robot_logs.py",
    }
    seen_p: set[Path] = set()
    found_protocol = False
    print("\n== protocol ==")
    for cand in protocol_candidates:
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved in seen_p or not cand.is_file():
            continue
        if cand.name in skip_names or cand.name.startswith("test"):
            continue
        if "skills" in cand.parts or ".agents" in cand.parts:
            continue
        seen_p.add(resolved)
        print(
            f"  {_size(cand):>6}  {cand}  ← local working copy, may be STALE "
            "(references/protocol.md; reconcile against protocol_intent.json)"
        )
        found_protocol = True
    if not found_protocol:
        print(
            "  (no protocol .py beside the log dir / sandbox CWD — "
            "continue with logs/image only)"
        )

    print("\n== protocol_intent.json (authoritative intent) ==")
    intent = None
    for d in search_dirs:
        cand = d / "protocol_intent.json"
        if cand.is_file():
            try:
                intent = json.loads(cand.read_text())
            except (OSError, ValueError):
                continue
            print(f"  {cand}")
            break
    if intent is None:
        print("  (missing — fall back to run_log claimed slots for intent)")
    else:
        print(f"  protocol_id: {intent.get('protocol_id')}")
        print(f"  created_at:  {intent.get('created_at')}")
        print(f"  files:       {json.dumps(intent.get('files'), default=str)}")
        for c in intent.get("commands", []):
            p = c.get("params", {})
            loc = (p.get("location") or {}).get("slotName")
            name = p.get("loadName") or p.get("pipetteName")
            cfg = p.get("configurationParams")
            print(
                f"    {c.get('commandType')} "
                + (f"{name} slot={loc}" if name else json.dumps(cfg, default=str))
            )
        print(
            "  ^ intended slots/nozzle come from HERE, not the local .py. "
            "If the .py disagrees, it is undeployed — a stale artifact, "
            "NOT a slot disagree."
        )

    run_log = root / "run_log.json"
    if run_log.exists():
        summarize_run_log(run_log)
    else:
        print("\n== run_log.json ==\n  missing")

    cal = root / "calibration.json"
    if cal.exists():
        try:
            c = json.loads(cal.read_text(encoding="utf-8"))
            print("\n== calibration.json ==")
            print(
                f"  robot={c.get('Robot')} version={c.get('Software Version')} "
                f"pull={c.get('Pull Timestamp')}"
            )
        except Exception:
            pass

    for name in TEXT_LOGS:
        path = root / name
        if not path.exists():
            continue
        print(f"\n== signals: {name} ==")
        if name == "odd_console.log":
            summarize_odd_csv(path)
        # Cap serial harder — it is huge and usually secondary
        is_serial = name == "serial.log"
        limit = min(args.max_hits, 8) if is_serial else args.max_hits
        hits, kinds = scan_text_log(path, max_hits=limit, serial=is_serial)
        if kinds:
            print(f"  kind tallies: {dict(kinds.most_common(10))}")
        if hits:
            print("  sample hits:")
            for h in hits:
                print(h)
        else:
            print("  (no high-signal lines after noise filter)")

    print(
        "\n== next =="
        "\n  If error.jpg exists, open/read it (references/error-image.md)"
        "\n  and inventory Flex slots independently of run_log slot names."
        "\n  If a protocol .py exists, extract declared load slots from source"
        "\n  (references/protocol.md). Fill the intended/claimed/observed"
        "\n  per-load table (SKILL.md §5) before opening Flex authoring."
        "\n  Expand ONE api.log window around Exception/ERROR_RECOVERY "
        "(sed -n 'L-30,L+50p')."
        "\n  See robot-log-triage/SKILL.md — root cause first; do not cat full logs."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
