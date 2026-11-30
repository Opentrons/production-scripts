"""One in-process call path for the existing summary and Jira agents.

Sub-agents can run at the same time (each has its own workspace). Two rules keep that safe:
- at most ABR_MAX_SUBAGENTS run at once, the rest wait for a slot;
- one run per (agent, robot) at a time. A second identical call joins the run in flight
  instead of starting another, so two quick "file a ticket for abr6" requests make one ticket.
"""

from __future__ import annotations

import asyncio
import os
import weakref
from pathlib import Path

_MAX = max(1, int(os.environ.get("ABR_MAX_SUBAGENTS", "4")))
_slots: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()  # one semaphore per event loop
_flights: dict[tuple, "_Flight"] = {}


class _Flight:
    def __init__(self, task: asyncio.Future):
        self.task = task
        self.waiters = 0


def _short(result, limit: int = 1500) -> str:
    text = result if isinstance(result, str) else getattr(result, "final_output", None)
    if not isinstance(text, str):
        text = "" if result is None else str(result)
    return text.strip()[:limit]


async def _once(kind: str, robot_ip: str, call):
    """Run call() under the concurrency cap, sharing one run per (kind, robot) among callers."""
    loop = asyncio.get_running_loop()
    key = (loop, kind, robot_ip)
    flight = _flights.get(key)
    if flight is None:
        slots = _slots.setdefault(loop, asyncio.Semaphore(_MAX))

        async def go():
            try:
                async with slots:
                    return await call()
            finally:
                _flights.pop(key, None)

        flight = _flights[key] = _Flight(asyncio.ensure_future(go()))
    flight.waiters += 1
    try:
        return await asyncio.shield(flight.task)
    except asyncio.CancelledError:
        # Stop the agent only when nobody is left waiting for it.
        if flight.waiters == 1:
            flight.task.cancel()
        raise
    finally:
        flight.waiters -= 1


async def run_summary(
    robot_ip: str,
    protocol_name: str | None = None,
    *,
    trigger: str | None = None,
) -> str:
    """Return the markdown the summary agent wrote, or its final message if it wrote none."""
    from agent import agent_runner

    async def call():
        return await agent_runner.summary_agent(robot_ip, protocol_name, trigger=trigger)

    result = await _once("summary", robot_ip, call)
    path = getattr(result, "summary_path", None)
    if path and Path(path).is_file() and Path(path).read_text().strip():
        return f"{_short(Path(path).read_text(), 8000)}\n\n(summary file: {path})"
    return _short(result)


async def run_jira(robot_ip: str, notes: str = "", *, trigger: str | None = None) -> str:
    del notes  # jira_agent takes no notes; pass them when that agent grows an arg
    from agent import agent_runner

    async def call():
        return await agent_runner.jira_agent(robot_ip, trigger=trigger)

    return _short(await _once("jira", robot_ip, call))


async def run_release_change(
    error: str,
    release: str,
    context: str = "",
    robot_ip: str = "",
    *,
    trigger: str | None = None,
) -> str:
    from agent import agent_runner

    key = f"{robot_ip}|{release}|{error[:200]}"
    return _short(
        await _once(
            "release_change",
            key,
            lambda: agent_runner.release_change_agent(
                error, release, context, robot_ip, trigger=trigger
            ),
        ),
        8000,
    )


async def run_driver_fix(script_id: str, robot_ip: str, error: str, *, trigger: str | None = None) -> dict:
    from abr_orchestrator import driver_fixes

    return await _once("driver", robot_ip, lambda: driver_fixes.propose(script_id, robot_ip, error, trigger=trigger))


async def run_custom_driver(
    robot: str, robot_ip: str, text: str, *, owner: str, by: str, allow_code: bool, trigger: str | None = None
) -> dict:
    from abr_orchestrator import driver_builds

    return await _once(
        "custom_driver",
        f"{robot_ip}|{owner}|{text[:200]}",
        lambda: driver_builds.build(robot, robot_ip, text, owner=owner, by=by, allow_code=allow_code, trigger=trigger),
    )


async def run_screen(robot_ip: str, goal: str, *, trigger: str | None = None) -> str:
    from agent import agent_runner

    return _short(await _once("screen", robot_ip, lambda: agent_runner.screen_agent(robot_ip, goal, trigger=trigger)))


def run_summary_sync(
    robot_ip: str,
    protocol_name: str | None = None,
    *,
    trigger: str | None = None,
) -> str:
    return asyncio.run(run_summary(robot_ip, protocol_name, trigger=trigger))


def run_jira_sync(robot_ip: str, notes: str = "", *, trigger: str | None = None) -> str:
    return asyncio.run(run_jira(robot_ip, notes, trigger=trigger))
