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

    for i, err in enumerate(errors[:5]):
        print(f"  error[{i}]: {json.dumps(err, default=str)[:400]}")

    for i, cmd in enumerate(failed[:8]):
        slim = {
            "commandType": cmd.get("commandType"),
            "status": cmd.get("status"),
            "error": cmd.get("error"),
            "startedAt": cmd.get("startedAt"),
            "completedAt": cmd.get("completedAt"),
        }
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
        seen_p.add(resolved)
        print(
            f"  {_size(cand):>6}  {cand}  ← read + evaluate via Flex skills "
            "(references/protocol.md; manually provided)"
        )
        found_protocol = True
    if not found_protocol:
        print(
            "  (no protocol.py — look for a manually provided .py in CWD, "
            "or continue with logs/image only)"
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
        "\n  If error.jpg exists, open/read it (references/error-image.md)."
        "\n  If protocol.py exists, read it and evaluate with opentrons-flex-skills"
        "\n  (references/protocol.md)."
        "\n  Expand ONE api.log window around Exception/ERROR_RECOVERY "
        "(sed -n 'L-30,L+50p')."
        "\n  See robot-log-triage/SKILL.md — root cause first; do not cat full logs."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
