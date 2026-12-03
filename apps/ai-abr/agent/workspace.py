"""A private sandbox root per agent run, so several agents can work at the same time.

Each run gets sandbox/workspaces/<id>/ holding its own logs/latest, protocol_intent.json
and error.jpg. Nothing in it is shared, so two robots (or two agents on one robot) never
read each other's evidence. The directory is deleted when the run ends.
"""

from __future__ import annotations

import asyncio
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from abr_runner.runner import _repo
from agent import artifact_lock
from logs import artifact_cache, log

_DEFAULT_ROOT = Path(__file__).resolve().parent.parent / "sandbox" / "workspaces"
ROOT = _DEFAULT_ROOT


def workspaces_root() -> Path:
    return ROOT if ROOT != _DEFAULT_ROOT else _repo() / "sandbox" / "workspaces"


def _collect(robot_ip: str, root: Path, need_image: bool) -> None:
    run_id = artifact_cache._latest_run_id(robot_ip)
    log.collect(robot_ip, root, need_image)
    (root / "logs" / "latest" / artifact_cache.MARKER).write_text(run_id)


@asynccontextmanager
async def workspace(robot_ip: str, *, need_image: bool = False):
    root = workspaces_root() / uuid.uuid4().hex
    root.mkdir(parents=True)
    try:
        await asyncio.to_thread(_collect, robot_ip, root, need_image)
        yield root
    finally:
        latest = root / "logs" / "latest"
        if (latest / artifact_cache.MARKER).exists():  # written last, so only complete collections
            # Keep sandbox/logs/latest pointing at the newest collection, as it did before.
            await asyncio.to_thread(artifact_lock.publish_latest, latest)
        await asyncio.to_thread(shutil.rmtree, root, True)
