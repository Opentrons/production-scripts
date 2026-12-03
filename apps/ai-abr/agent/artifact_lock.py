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

from abr_runner.runner import _repo

_DEFAULT_LOCK = Path(__file__).resolve().parent.parent / "sandbox" / ".artifacts.lock"
_DEFAULT_LATEST = _DEFAULT_LOCK.parent / "logs" / "latest"
LOCK = _DEFAULT_LOCK
LATEST = _DEFAULT_LATEST


def _lock_path() -> Path:
    return LOCK if LOCK != _DEFAULT_LOCK else _repo() / "sandbox" / ".artifacts.lock"


def _latest_path() -> Path:
    return LATEST if LATEST != _DEFAULT_LATEST else _repo() / "sandbox" / "logs" / "latest"


@contextlib.asynccontextmanager
async def artifacts_locked():
    lock = _lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "w") as fh:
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
    lock = _lock_path()
    latest = _latest_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        try:
            latest.parent.mkdir(parents=True, exist_ok=True)
            staged = latest.with_name(f"latest.{uuid.uuid4().hex}")
            shutil.copytree(src, staged)
            shutil.rmtree(latest, ignore_errors=True)
            os.replace(staged, latest)
            return True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
