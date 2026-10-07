"""SSE snapshots for fleet, running agents, and pending approvals."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timezone


def _frame(name: str, value) -> str:
    payload = json.dumps(value, sort_keys=True, default=str)
    return f"event: {name}\ndata: {payload}\n\n"


async def live_frames(state_dir, user, is_disconnected):
    from abr_orchestrator import agents_catalog, fleet, store
    from abr_orchestrator.robots_api import active_snapshot

    last: dict[str, str] = {}
    last_beat = None
    loop = asyncio.get_running_loop()
    while not await is_disconnected():
        snap = {
            "fleet": fleet.snapshot(state_dir, active_snapshot()),
            "agents": agents_catalog.running(state_dir),
            "approvals": store.pending_for(state_dir, user),
        }
        for name, value in snap.items():
            raw = json.dumps(value, sort_keys=True, default=str)
            digest = hashlib.sha256(raw.encode()).hexdigest()
            if last.get(name) != digest:
                last[name] = digest
                yield f"event: {name}\ndata: {raw}\n\n"
        now = loop.time()
        if last_beat is None or now - last_beat >= 15:
            last_beat = now
            yield _frame("heartbeat", {"t": datetime.now(timezone.utc).isoformat()})
        await asyncio.sleep(2)
