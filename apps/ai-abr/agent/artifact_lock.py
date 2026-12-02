"""Serialize agents that rewrite the shared sandbox artifact files.

Only the error agent still works in the shared `sandbox/` root. Summary and Jira
agents get a private workspace (agent/workspace.py) and do not take this lock.
"""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import os
import shutil
import uuid
from pathlib import Path

LOCK = Path(__file__).resolve().parent.parent / "sandbox" / ".artifacts.lock"
LATEST = LOCK.parent / "logs" / "latest"


@contextlib.asynccontextmanager
async def artifacts_locked():
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as fh:
        await asyncio.to_thread(fcntl.flock, fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def publish_latest(src: Path) -> bool:
    """Best-effort copy of one collection to sandbox/logs/latest, the lab-wide "most recent".

    Skips when an agent holds the lock, because it may be reading that directory.
    """
    if not src.is_dir():
        return False
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        try:
            LATEST.parent.mkdir(parents=True, exist_ok=True)
            staged = LATEST.with_name(f"latest.{uuid.uuid4().hex}")
            shutil.copytree(src, staged)
            shutil.rmtree(LATEST, ignore_errors=True)
            os.replace(staged, LATEST)
            return True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
