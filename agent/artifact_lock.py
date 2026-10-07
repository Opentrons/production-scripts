"""Serialize agents that rewrite the shared sandbox artifact files."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
from pathlib import Path

# ponytail: one lock for every robot; split sandbox/logs per robot if runs overlap enough to matter
LOCK = Path(__file__).resolve().parent.parent / "sandbox" / ".artifacts.lock"


@contextlib.asynccontextmanager
async def artifacts_locked():
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as fh:
        await asyncio.to_thread(fcntl.flock, fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
