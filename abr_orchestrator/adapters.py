"""One in-process call path for the existing summary and Jira agents."""

from __future__ import annotations

import asyncio


def _short(result) -> str:
    text = result if isinstance(result, str) else getattr(result, "final_output", None)
    if not isinstance(text, str):
        text = "" if result is None else str(result)
    return text.strip()[:1500]


def run_summary(robot_ip: str, protocol_name: str | None = None) -> str:
    from agent import agent_runner

    return _short(asyncio.run(agent_runner.summary_agent(robot_ip, protocol_name)))


def run_jira(robot_ip: str, notes: str = "") -> str:
    del notes  # ponytail: jira_agent takes no notes; pass them when that agent grows an arg
    from agent import agent_runner

    return _short(asyncio.run(agent_runner.jira_agent(robot_ip)))
