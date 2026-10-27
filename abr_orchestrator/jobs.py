"""Sub-agents the web orchestrator started in the background, and the turn that reports them.

summarize and file_ticket start their sub-agent here and return at once, so the orchestrator
ends its turn and tells the user to hold. When every sub-agent of a chat has finished and no turn
is streaming in that chat, the orchestrator runs one more live turn with their results, which the
page follows like any other turn.

Jobs live in this process's memory: a restart drops the ones in flight.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

logger = logging.getLogger("abr_orchestrator.jobs")

_RESUME = (
    "Automatic message, not from the user: the background sub-agents you started have finished. "
    "Report their results to the user now, as you would have if the tools had returned them directly. "
    "Do not start the same sub-agents again.\n"
)


@dataclass
class Job:
    id: str
    conversation_id: str
    agent: str
    robot: str
    user: object
    started_at: str
    result: dict | None = None
    task: asyncio.Task | None = field(default=None, repr=False)


_jobs: dict[str, list[Job]] = {}  # conversation id -> jobs not reported yet
_busy: set[str] = set()  # conversation ids with a turn streaming
_resuming: dict[str, asyncio.Task] = {}  # conversation id -> the turn reporting results


def _public(job: Job) -> dict:
    return {
        "job_id": job.id,
        "agent": job.agent,
        "robot": job.robot,
        "started_at": job.started_at,
        "done": job.result is not None,
    }


def spawn(context, agent: str, robot: str, work) -> dict:
    """Run the coroutine `work` in the background for this chat. Returns what the tool reports."""
    from abr_orchestrator.auth import User

    conv_id = context.conversation_id
    for job in _jobs.get(conv_id, []):
        if job.agent == agent and job.robot == robot and job.result is None:
            work.close()
            return {**_public(job), "status": "already running"}
    job = Job(
        id=uuid.uuid4().hex[:12],
        conversation_id=conv_id,
        agent=agent,
        robot=robot,
        user=User(id=context.user_id, name=context.user_id, role=context.role),
        started_at=datetime.now(timezone.utc).isoformat(),
    )
    job.task = asyncio.create_task(_run(job, work))
    _jobs.setdefault(conv_id, []).append(job)
    return {**_public(job), "status": "started"}


async def _run(job: Job, work) -> None:
    try:
        job.result = await work
    except Exception as exc:
        job.result = {"robot": job.robot, "error": f"{type(exc).__name__}: {exc}"[:500]}
    _maybe_resume(job.conversation_id)


def status(conv_id: str) -> dict:
    return {"jobs": [_public(job) for job in _jobs.get(conv_id, [])], "resuming": conv_id in _resuming}


def turn_started(conv_id: str) -> None:
    _busy.add(conv_id)


def turn_ended(conv_id: str) -> None:
    _busy.discard(conv_id)
    _maybe_resume(conv_id)


def _maybe_resume(conv_id: str) -> None:
    jobs = _jobs.get(conv_id)
    if not jobs or conv_id in _busy or any(job.result is None for job in jobs):
        return
    del _jobs[conv_id]
    _busy.add(conv_id)
    _resuming[conv_id] = asyncio.create_task(_resume(conv_id, jobs))


async def _resume(conv_id: str, jobs: list[Job]) -> None:
    try:
        await _report(conv_id, jobs)
    finally:
        # The turn's end may already have started the next report for this chat.
        if _resuming.get(conv_id) is asyncio.current_task():
            del _resuming[conv_id]


async def _report(conv_id: str, jobs: list[Job]) -> None:
    from abr_orchestrator import store, stream
    from abr_runner.runner import _state

    try:
        conv = next((row for row in store.list_conversations(_state()) if row["id"] == conv_id), None)
        if conv is None:
            raise LookupError("the chat was deleted")
    except Exception:
        logger.exception("cannot report sub-agents to %s", conv_id)
        turn_ended(conv_id)
        return
    results = [{"agent": job.agent, **job.result} for job in jobs]
    artifacts = [item["artifact"] for item in results if isinstance(item.get("artifact"), dict)]
    text = _RESUME + json.dumps(results, default=str)
    lead = [{"type": "data-artifact", "data": artifact} for artifact in artifacts]
    turn = stream.start_turn(conv, jobs[-1].user, text, lead_parts=lead)
    await turn.task
