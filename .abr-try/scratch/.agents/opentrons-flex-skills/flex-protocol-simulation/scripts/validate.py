#!/usr/bin/env python3
"""
validate.py — the mandatory Flex protocol validation gate.

Runs, in order:
  1. Python syntax check (ast.parse)
  2. opentrons_simulate

Exit code 0 only if BOTH pass. Use before delivering any protocol:

    python validate.py /path/to/protocol.py [--custom-labware DIR]

A syntax check alone is NOT sufficient — the simulator catches slot conflicts,
invalid labware, tip-tracking, volume/capacity, gripper, and API-version errors
that static analysis cannot. Never deliver a protocol that has not passed here.
"""
import argparse
import ast
import subprocess
import sys
from pathlib import Path


def syntax_check(path: Path) -> bool:
    print(f"[1/2] Syntax check: {path.name}")
    try:
        ast.parse(path.read_text())
    except SyntaxError as e:
        print(f"  FAIL — SyntaxError: {e}")
        return False
    print("  OK")
    return True


def simulate(path: Path, custom_labware: str | None) -> bool:
    print(f"[2/2] opentrons_simulate: {path.name}")
    cmd = ["opentrons_simulate"]
    if custom_labware:
        cmd.append(f"--custom-labware-path={custom_labware}")
    cmd.append(str(path))
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        # Fall back to the module form if the console script isn't on PATH.
        cmd = [sys.executable, "-m", "opentrons.simulate"]
        if custom_labware:
            cmd.append(f"--custom-labware-path={custom_labware}")
        cmd.append(str(path))
        result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        print("  FAIL — simulation error:")
        # Show the tail of stderr/stdout where the traceback lives.
        tail = (result.stderr or result.stdout).strip().splitlines()[-25:]
        for line in tail:
            print("    " + line)
        return False
    print("  OK — protocol simulated cleanly.")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="Flex protocol validation gate.")
    ap.add_argument("protocol", type=Path, help="Path to the .py protocol file")
    ap.add_argument("--custom-labware", default=None,
                    help="Directory of custom labware JSON, if any")
    args = ap.parse_args()

    if not args.protocol.exists():
        print(f"No such file: {args.protocol}")
        return 2

    if not syntax_check(args.protocol):
        print("\nRESULT: FAIL (syntax). Fix and re-run.")
        return 1
    if not simulate(args.protocol, args.custom_labware):
        print("\nRESULT: FAIL (simulation). Read the traceback, fix, re-run.")
        return 1

    print("\nRESULT: PASS. Safe to deliver alongside the plain-language summary.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
