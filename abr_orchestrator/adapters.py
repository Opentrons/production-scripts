"""One in-process call path for the existing summary and Jira agents."""

from __future__ import annotations

import asyncio
from pathlib import Path


def _short(result, limit: int = 1500) -> str:
    text = result if isinstance(result, str) else getattr(result, "final_output", None)
    if not isinstance(text, str):
        text = "" if result is None else str(result)
    return text.strip()[:limit]


async def run_summary(
    robot_ip: str,
    protocol_name: str | None = None,
    *,
    trigger: str | None = None,
) -> str:
    """Return the markdown the summary agent wrote, or its final message if it wrote none."""
    from agent import agent_runner

    result = await agent_runner.summary_agent(robot_ip, protocol_name, trigger=trigger)
    path = getattr(result, "summary_path", None)
    if path and Path(path).is_file() and Path(path).read_text().strip():
        return f"{_short(Path(path).read_text(), 8000)}\n\n(summary file: {path})"
    return _short(result)


async def run_jira(robot_ip: str, notes: str = "", *, trigger: str | None = None) -> str:
    del notes  # jira_agent takes no notes; pass them when that agent grows an arg
    from agent import agent_runner

    return _short(await agent_runner.jira_agent(robot_ip, trigger=trigger))


def run_summary_sync(
    robot_ip: str,
    protocol_name: str | None = None,
    *,
    trigger: str | None = None,
) -> str:
    return asyncio.run(run_summary(robot_ip, protocol_name, trigger=trigger))


def run_jira_sync(robot_ip: str, notes: str = "", *, trigger: str | None = None) -> str:
    return asyncio.run(run_jira(robot_ip, notes, trigger=trigger))
