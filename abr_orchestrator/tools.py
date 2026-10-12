"""Registry tools. Mutating calls read the user and role from the run context."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from agents import RunContextWrapper, function_tool

import abr_runner
from abr_orchestrator import adapters
from abr_orchestrator.context import OrchestratorContext
from abr_runner.runner import CATALOG, ROBOTS, _state

logger = logging.getLogger("abr_orchestrator.tools")

_ROLES = ("manager", "developer", "operator", "admin")
_MORE = "\n\u2026 more available"


def _actor(ctx: RunContextWrapper[OrchestratorContext]) -> OrchestratorContext:
    context = getattr(ctx, "context", None)
    if not isinstance(context, OrchestratorContext):
        raise RuntimeError("missing OrchestratorContext")
    return context


def _allow(role: str, *roles: str) -> None:
    if role not in roles:
        raise PermissionError(role)


def _audit(context: OrchestratorContext, action: str, target: str, result: str | None = None) -> None:
    try:
        from abr_orchestrator.store import audit
    except ImportError:
        return
    try:
        audit(
            _state(),
            {"id": context.user_id, "role": context.role},
            action,
            target,
            result,
        )
    except Exception:
        return


def _clip(value):
    if isinstance(value, str):
        return value[:1500] + _MORE if len(value) > 1500 else value
    if isinstance(value, list):
        return [_clip(item) for item in value[:20]]
    if isinstance(value, dict):
        return {key: _clip(item) for key, item in value.items()}
    return value


def _json(value) -> str:
    return json.dumps(_clip(value), separators=(",", ":"))


def _robot_ip(robot: str) -> str:
    """Driver id (abr6), robot name (Ultima), or a bare IP. Case-insensitive."""
    key = robot.strip().lower()
    for name, ip in [*CATALOG, *ROBOTS.items()]:
        if key in (name.lower(), ip):
            return ip
    raise ValueError(f"unknown robot {robot!r}; known: {', '.join(sorted({n for n, _ in CATALOG} | set(ROBOTS)))}")


def _who(ctx: RunContextWrapper[OrchestratorContext]) -> str:
    actor = _actor(ctx)
    return f"{actor.user_id} ({actor.role})"


def list_scripts() -> str:
    """List registered scripts."""
    return _json(abr_runner.list_scripts(_state()))


async def start_run(
    ctx: RunContextWrapper[OrchestratorContext],
    script_id: str,
    reason: str,
    params_json: str = "{}",
) -> str:
    """Enqueue a script. Does not execute it."""
    actor = _actor(ctx)
    _allow(actor.role, "developer", "operator", "admin")
    run_id = abr_runner.enqueue(
        _state(),
        script_id,
        json.loads(params_json or "{}"),
        requested_by=_who(ctx),
        reason=reason,
    )
    _audit(actor, "start_run", script_id, run_id)
    return _json({"run_id": run_id})


async def cancel_run(ctx: RunContextWrapper[OrchestratorContext], run_id: str, reason: str) -> str:
    """Cancel a queued or running run."""
    actor = _actor(ctx)
    _allow(actor.role, "operator", "admin")
    abr_runner.request_cancel(_state(), run_id, requested_by=f"{_who(ctx)}: {reason}")
    _audit(actor, "cancel_request", run_id, reason)
    return _json({"run_id": run_id, "status": abr_runner.get_run(_state(), run_id)["status"]})


def get_run(run_id: str) -> str:
    """Fetch one run."""
    return _json(abr_runner.get_run(_state(), run_id))


def query_runs(script_id: str = "", status: str = "", since: str = "") -> str:
    """Query runs."""
    return _json(abr_runner.query_runs(_state(), script_id, status, since))


def compare_runs(run_ids: str) -> str:
    """Compare metrics for comma-separated run ids."""
    ids = [part.strip() for part in run_ids.split(",") if part.strip()]
    return _json(abr_runner.get_metrics(_state(), ids[:20]))


def metric_trend(script_id: str, metric: str, since: str) -> str:
    """Daily average of one metric."""
    return _json(abr_runner.metric_trend(_state(), script_id, metric, since))


def find_similar_failures(run_id: str = "", error_signature: str = "") -> str:
    """Find runs with the same error signature."""
    sig = error_signature
    if not sig and run_id:
        sig = abr_runner.get_run(_state(), run_id).get("error_signature") or ""
    rows = abr_runner.find_by_error_signature(_state(), sig) if sig else []
    return _json(rows)


def read_summary(run_id: str) -> str:
    """Read summary_path when that file exists."""
    path = abr_runner.get_run(_state(), run_id).get("summary_path")
    text = Path(path).read_text() if path and Path(path).is_file() else None
    return _json({"summary": text})


def _failure(exc: Exception) -> str:
    # A raised error would make the SDK cancel the sub-agents running beside this one.
    return f"{type(exc).__name__}: {exc}"[:500]


async def _deploy(actor: OrchestratorContext, agent: str, robot: str, work) -> str:
    """Web chat: start the sub-agent in the background. CLI: wait for its result."""
    if actor.background:
        from abr_orchestrator import jobs

        return json.dumps(jobs.spawn(actor, agent, robot, work))
    return json.dumps(await work)


async def _summary(actor: OrchestratorContext, robot: str, ip: str) -> dict:
    try:
        text = await adapters.run_summary(ip, trigger=f"orchestrator:{actor.user_id}")
    except Exception as exc:
        return {"robot": robot, "ip": ip, "summary": None, "error": _failure(exc)}
    if not isinstance(text, str) or not text.strip():
        return {"robot": robot, "ip": ip, "summary": None}
    out = {"robot": robot, "ip": ip, "summary": text}
    # The "(summary file: ...)" footer is for the model, not for the document.
    body = re.sub(r"\n+\(summary file: [^\n]*\)\s*$", "", text)
    artifact = _attach(actor, f"{robot} protocol run summary", body)
    out["artifact" if artifact else "artifact_error"] = artifact or "the summary could not be attached to the chat"
    return out


async def summarize(ctx: RunContextWrapper[OrchestratorContext], robot: str) -> str:
    """Deploy the summary agent on a robot (e.g. "abr6"). It pulls that robot's latest
    protocol run logs itself and writes a markdown summary. Takes a few minutes.
    Call it for several robots in the same turn to run them in parallel."""
    actor = _actor(ctx)
    ip = _robot_ip(robot)
    return await _deploy(actor, "summary", robot, _summary(actor, robot, ip))


def _attach(actor: OrchestratorContext, title: str, markdown: str) -> dict | None:
    """Save a document to this chat. The stream turns the returned reference into a card."""
    from abr_orchestrator import store

    try:
        return store.save_artifact(_state(), actor.conversation_id, title, markdown, f"{actor.user_id} ({actor.role})")
    except Exception:
        logger.exception("could not save artifact %r", title)
        return None


async def attach_summary(ctx: RunContextWrapper[OrchestratorContext], run_id: str = "", file_name: str = "") -> str:
    """Attach an existing summary file to the chat as a document the user can open and download.
    Pass a registry run_id (its summary file) or the summary file's name. Call it whenever your
    answer relies on a summary file, instead of quoting its path."""
    from abr_orchestrator import fleet

    try:
        if run_id:
            found = abr_runner.get_run(_state(), run_id).get("summary_path")
            if not found or not Path(found).is_file():
                raise ValueError("that run has no summary file")
            path = Path(found)
            text = path.read_text(errors="replace")
        else:
            path = Path(file_name)
            text = fleet.read_summary_file(path.name)
    except Exception as exc:
        return json.dumps({"error": _failure(exc)})
    artifact = _attach(_actor(ctx), path.stem, text)
    if artifact is None:
        return json.dumps({"error": "could not attach the summary"})
    return json.dumps({"artifact": artifact})


async def create_artifact(ctx: RunContextWrapper[OrchestratorContext], title: str, markdown: str) -> str:
    """Attach a markdown document to the chat so the user can open, copy and download it.
    Use it for reports and write-ups longer than a few lines (weekly report, comparison,
    run write-up). Not for short answers. Reply with one or two sentences; do not repeat the document."""
    artifact = _attach(_actor(ctx), title, markdown)
    if artifact is None:
        return json.dumps({"error": "could not save the document; put it in your reply instead"})
    return json.dumps({"artifact": artifact})


async def file_ticket(
    ctx: RunContextWrapper[OrchestratorContext],
    robot: str,
    notes: str = "",
) -> str:
    """Deploy the Jira agent on a robot (e.g. "abr6"). It pulls that robot's latest
    protocol run logs itself and files one Bug, or explains why it did not.
    Call it for several robots in the same turn to run them in parallel."""
    actor = _actor(ctx)
    _allow(actor.role, "developer", "operator", "admin")
    ip = _robot_ip(robot)
    return await _deploy(actor, "jira", robot, _ticket(actor, robot, ip, notes))


async def _ticket(actor: OrchestratorContext, robot: str, ip: str, notes: str) -> dict:
    try:
        text = await adapters.run_jira(ip, notes, trigger=f"orchestrator:{actor.user_id}")
    except Exception as exc:
        error = _failure(exc)
        _audit(actor, "file_ticket", robot, f"error: {error}")
        return _clip({"robot": robot, "ip": ip, "ticket": None, "error": error})
    if not isinstance(text, str) or not text.strip():
        text = None
    _audit(actor, "file_ticket", robot, text)
    return _clip({"robot": robot, "ip": ip, "ticket": text})


def list_schedules() -> str:
    """List schedules."""
    return _json(abr_runner.list_schedules(_state()))


async def fleet_status() -> str:
    """What each robot is doing right now: live protocol runs from the robot's own HTTP API,
    its latest run, and any registry driver process. Use this for "what's running" questions."""
    from abr_orchestrator import fleet, robots_api

    snap = robots_api.active_snapshot()
    if not snap:
        import httpx2 as httpx

        cache = robots_api.RobotCache()
        async with httpx.AsyncClient() as client:
            await cache.poll_once(list(ROBOTS.values()), client)
        snap = cache.snapshot()
    robots = fleet.snapshot(_state(), snap)
    for row in robots:
        runs = row.pop("protocol_runs")
        row["live_runs"] = [run for run in runs if run["status"] == "live"]
        row["latest_run"] = runs[-1] if runs else None
    return _json(robots)


async def get_robot_run(robot: str, run_id: str) -> str:
    """One protocol run straight from the robot's own API: status, errors, setup, the failed
    commands, and the last few commands. Use it when asked what happened in a robot run."""
    import httpx2 as httpx

    from abr_orchestrator import robots_api

    ip = _robot_ip(robot)
    cache = robots_api._active or robots_api.RobotCache()
    async with httpx.AsyncClient() as client:
        detail = await cache.run_detail(ip, run_id, client)
        commands = []
        if detail["reachable"]:
            try:
                commands = await cache.run_commands(ip, run_id, client)
            except Exception as exc:
                detail["commands_error"] = _failure(exc)
    run = detail.get("run") or {}
    detail["run"] = {key: run.get(key) for key in (
        "id", "status", "well", "protocolName", "createdAt", "startedAt", "completedAt", "errors",
        "hasEverEnteredErrorRecovery", "pipettes", "modules", "labware", "actions",
    )}
    detail["command_count"] = len(commands)
    detail["failed_commands"] = [cmd for cmd in commands if cmd["status"] == "failed"]
    detail["last_commands"] = commands[-5:]
    return _json(detail)


_HIDDEN = {
    "manager": {"start_run", "cancel_run", "file_ticket"},
    "developer": {"cancel_run"},
}
_ALL = [
    function_tool(list_scripts),
    function_tool(start_run),
    function_tool(cancel_run, needs_approval=True),
    function_tool(get_run),
    function_tool(query_runs),
    function_tool(compare_runs),
    function_tool(metric_trend),
    function_tool(find_similar_failures),
    function_tool(read_summary),
    function_tool(summarize),
    function_tool(attach_summary),
    function_tool(create_artifact),
    function_tool(file_ticket, needs_approval=True),
    function_tool(list_schedules),
    function_tool(fleet_status),
    function_tool(get_robot_run),
]


def tools_for(role: str) -> list:
    if role not in _ROLES:
        raise ValueError(role)
    hidden = _HIDDEN.get(role, ())
    return [tool for tool in _ALL if tool.name not in hidden]
