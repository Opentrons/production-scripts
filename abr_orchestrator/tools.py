"""Registry tools. Mutating calls read the user and role from the run context."""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from pathlib import Path

from agents import RunContextWrapper, function_tool
from pydantic import BaseModel

import abr_runner
from abr_orchestrator import adapters
from abr_orchestrator.context import OrchestratorContext
from abr_runner.runner import CATALOG, ROBOTS, _state

logger = logging.getLogger("abr_orchestrator.tools")

_ROLES = ("manager", "developer", "operator", "admin")
_MORE = "\n\u2026 more available"
# Script config the runner joins onto a run; it never answers a question about the run.
_RUNNER_ONLY = ("command", "workdir", "params_schema", "timeout_s", "tags", "pid")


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


def _clip(value, rows: int = 20):
    if isinstance(value, str):
        return value[:1500] + _MORE if len(value) > 1500 else value
    if isinstance(value, list):
        out = [_clip(item, rows) for item in value[:rows]]
        if len(value) > rows:
            out.append(f"\u2026 {len(value) - rows} more not shown; narrow the filters")
        return out
    if isinstance(value, dict):
        return {key: _clip(item, rows) for key, item in value.items()}
    return value


def _json(value, rows: int = 20) -> str:
    return json.dumps(_clip(value, rows), separators=(",", ":"))


def _known_robots() -> dict[str, str]:
    from abr_orchestrator.fleet import robot_ips

    return robot_ips(_state())


def _robot_name(ip: str | None) -> str:
    for name, known in [*CATALOG, *_known_robots().items()]:
        if known == ip:
            return name
    return f"unknown robot at {ip}"


def _robot_ip(robot: str) -> str:
    """Driver id (abr6), robot name (Ultima), or a bare IP. Case-insensitive."""
    key = robot.strip().lower()
    known = _known_robots()
    for name, ip in [*CATALOG, *known.items()]:
        if key in (name.lower(), ip):
            return ip
    raise ValueError(f"unknown robot {robot!r}; known: {', '.join(sorted({n for n, _ in CATALOG} | set(known)))}")


def _who(ctx: RunContextWrapper[OrchestratorContext]) -> str:
    actor = _actor(ctx)
    return f"{actor.user_id} ({actor.role})"


def list_scripts() -> str:
    """Registered driver scripts. Each script_id is the driver for one robot (abr6 drives abr6).
    params lists the keys start_run accepts in params_json, with allowed values and defaults."""
    out = []
    for row in abr_runner.list_scripts(_state()):
        tags = json.loads(row["tags"] or "[]")
        props = json.loads(row["params_schema"] or "{}").get("properties", {})
        out.append({
            "script_id": row["script_id"],
            "ip": next((tag[3:] for tag in tags if tag.startswith("ip:")), None),
            "enabled": bool(row["enabled"]),
            "params": {key: {k: spec[k] for k in ("enum", "default") if k in spec} for key, spec in props.items()},
        })
    return _json(out)


async def start_run(
    ctx: RunContextWrapper[OrchestratorContext],
    script_id: str,
    reason: str,
    params_json: str = "{}",
) -> str:
    """Queue a robot driver (script_id, e.g. "abr6") for the runner to start. reason goes to the
    audit log. params_json is a JSON object; '{"start": "resume"}' continues from the driver's
    checkpoint. '{"start": "next"}' reads the robot's newest run and launches the other protocol.
    Returns the registry run_id. It does not talk to the robot itself."""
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
    """Cancel a queued or running registry driver run. It stops the local driver process only;
    a protocol already running on the robot keeps running."""
    actor = _actor(ctx)
    _allow(actor.role, "operator", "admin")
    abr_runner.request_cancel(_state(), run_id, requested_by=f"{_who(ctx)}: {reason}")
    _audit(actor, "cancel_request", run_id, reason)
    return _json({"run_id": run_id, "status": abr_runner.get_run(_state(), run_id)["status"]})


def get_run(run_id: str) -> str:
    """One registry driver run by run_id: script_id, status, started_at, finished_at, run_dir,
    error_excerpt (the last 2 KB of the driver's stderr), error_signature, summary_path. This is the
    driver process, not a protocol run; for one protocol run on a robot use get_robot_run."""
    run = abr_runner.get_run(_state(), run_id)
    for key in _RUNNER_ONLY:
        run.pop(key, None)
    return _json(run)


def query_runs(script_id: str = "", status: str = "", since: str = "", cursor: str = "", limit: int = 20) -> str:
    """Registry driver runs, newest first. Each row is one supervised driver process
    (python main.py <robot>) that loops protocols for days, not one protocol run. script_id is the
    driver id (abr6). status is one of queued, running, succeeded, failed, timed_out, crashed,
    cancelled; it says how the driver process ended. since is an ISO UTC timestamp on created_at.
    Returns at most limit rows (up to 50); when next_cursor is set there are more, so pass it back as
    cursor. total and counts (by status and by script_id) cover every matching run, not just this
    page: quote them for any number. The registry does not see protocols on robots it did not
    start: use fleet_status for what a robot is doing now."""
    state = _state()
    page = abr_runner.query_runs(state, script_id, status, since, limit=max(1, min(limit, 50)), cursor=cursor or None)
    every, more = [], None
    while True:
        chunk = abr_runner.query_runs(state, script_id, status, since, limit=500, cursor=more)
        every += chunk["runs"]
        if not (more := chunk["cursor"]):
            break
    counts = {key: dict(Counter(row[key] for row in every)) for key in ("status", "script_id")}
    return _json({"total": len(every), "counts": counts, "runs": page["runs"], "next_cursor": page["cursor"]}, rows=50)


def protocol_outcomes(robot: str = "", software: str = "", since: str = "") -> str:
    """Finished protocol runs on any robot, whether a driver started them (source driver) or the
    robot poller only saw them (source detected, leg empty). counts covers every matching run,
    grouped by robot, software (api_version), protocol, leg and outcome, with avg_duration_s over
    the runs that have one: quote counts and total for any number, never the length of outcomes,
    which holds only the newest 20 rows. Each row has setup_s (created to started), duration_s
    (started to completed), command_count, error_count, error_recovery, and robot memory in MB from
    SSH samples taken while the run was live: mem_used_* is the robot's used RAM, server_rss_* the
    robot-server process; start/end are the first and last samples, mem_samples how many. Null
    memory means no sample was taken, not zero. Filter by robot
    (abr6), software (loose: "10.1" matches every 10.1 build, "10.1 alpha 6" matches
    10.1.0-alpha.6), or ISO UTC since. versions lists every software version recorded per robot; an
    empty list means no outcomes are recorded yet, not that no robot runs that version. For the
    software a robot runs right now, use fleet_status."""
    ip = _robot_ip(robot) if robot.strip() else None
    rows = abr_runner.query_outcomes(_state(), ip, software or None, since or None, limit=1_000_000)
    for row in rows:
        row["robot"] = _robot_name(row["robot_ip"])
    groups: dict[tuple, list] = {}
    for row in rows:
        key = (row["robot"], row["api_version"], row["protocol_name"], row["leg"], row["outcome"])
        groups.setdefault(key, []).append(row.get("duration_s"))
    fields = ("robot", "software", "protocol", "leg", "outcome")
    counts = []
    for key, durations in groups.items():
        timed = [d for d in durations if d is not None]
        avg = round(sum(timed) / len(timed), 1) if timed else None
        counts.append({**dict(zip(fields, key)), "runs": len(durations), "avg_duration_s": avg})
    versions = abr_runner.outcome_versions(_state(), ip)
    for row in versions:
        row["robot"] = _robot_name(row["robot_ip"])
    return _json({"total": len(rows), "counts": counts, "outcomes": rows[:20], "versions": versions}, rows=500)


def find_similar_failures(run_id: str = "", error_signature: str = "") -> str:
    """Registry driver runs whose stderr normalized to the same error_signature, given a run_id or
    a signature. A match means the driver failed the same way; it does not prove the same
    protocol-engine error on the robot."""
    sig = error_signature
    if not sig and run_id:
        sig = abr_runner.get_run(_state(), run_id).get("error_signature") or ""
    rows = abr_runner.find_by_error_signature(_state(), sig) if sig else []
    return _json(rows)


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
    artifact = _attach(actor, f"{robot} protocol run summary", body, tags=[robot])
    out["artifact" if artifact else "artifact_error"] = artifact or "the summary could not be attached to the chat"
    return out


async def summarize(ctx: RunContextWrapper[OrchestratorContext], robot: str) -> str:
    """Deploy the summary agent on a robot (e.g. "abr6"). It pulls that robot's latest
    protocol run logs itself and writes a markdown summary. Takes a few minutes.
    Call it for several robots in the same turn to run them in parallel."""
    actor = _actor(ctx)
    ip = _robot_ip(robot)
    return await _deploy(actor, "summary", robot, _summary(actor, robot, ip))


def _attach(
    actor: OrchestratorContext, title: str, markdown: str, filename: str | None = None, tags: list[str] | None = None
) -> dict | None:
    """Save a document to this chat. The stream turns the returned reference into a card."""
    from abr_orchestrator import store

    try:
        return store.save_artifact(
            _state(), actor.conversation_id, title, markdown, f"{actor.user_id} ({actor.role})", filename, tags
        )
    except Exception:
        logger.exception("could not save artifact %r", title)
        return None


async def read_summary(ctx: RunContextWrapper[OrchestratorContext], run_id: str = "", file_name: str = "") -> str:
    """Read a summary file and attach it to the chat as a document the user can open and download.
    Pass a registry run_id (its summary file) or a summary file's name from the summaries
    directory. Returns the text (long files are cut at 8000 characters) and the artifact."""
    from abr_orchestrator import fleet

    try:
        if run_id:
            found = abr_runner.get_run(_state(), run_id).get("summary_path")
            if not found or not Path(found).is_file():
                raise ValueError("that run has no summary file")
            path = Path(found)
            text = path.read_text(errors="replace")
        elif file_name:
            path = Path(file_name)
            text = fleet.read_summary_file(path.name)
        else:
            raise ValueError("pass run_id or file_name")
    except Exception as exc:
        return json.dumps({"error": _failure(exc)})
    out = {"summary": text[:8000] + _MORE if len(text) > 8000 else text}
    artifact = _attach(_actor(ctx), path.stem, text)
    out["artifact" if artifact else "artifact_error"] = artifact or "the summary could not be attached to the chat"
    return json.dumps(out)


async def create_artifact(
    ctx: RunContextWrapper[OrchestratorContext], title: str, markdown: str, robots: list[str] | None = None
) -> str:
    """Attach a markdown document to the chat so the user can open, copy and download it.
    Use it for reports and write-ups longer than a few lines (weekly report, comparison,
    run write-up). Not for short answers. Reply with one or two sentences; do not repeat the document.
    robots: the fleet robots the document is about (e.g. ["abr6", "abr10"]); they tag it on the
    Reports page. Omit it to tag every robot the document names."""
    tags = None
    if robots:
        known = _known_robots()
        tags = [name for name in known if name.lower() in {r.strip().lower() for r in robots}] or None
    artifact = _attach(_actor(ctx), title, markdown, tags=tags)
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


async def investigate_release_change(
    ctx: RunContextWrapper[OrchestratorContext],
    error: str,
    release: str,
    robot: str = "",
    context: str = "",
) -> str:
    """Deploy the Release-change agent to map an Opentrons runtime/test error to commits and
    diffs in a known release or alpha. Use for a specific functional symptom (for example no tip
    detected) or when release changes touched the subsystem that owns the failure. Skip pure
    infra/auth/network failures, cases without a release, and failures already owned by a more
    specific agent."""
    if not error.strip():
        return json.dumps({"error": "error is required"})
    if not release.strip():
        return json.dumps({"error": "release or alpha is required"})
    actor = _actor(ctx)
    ip = _robot_ip(robot) if robot.strip() else ""
    target = robot.strip() or release.strip()
    return await _deploy(
        actor,
        "release_change",
        target,
        _release_change_analysis(actor, error, release, robot.strip(), ip, context),
    )


async def _release_change_analysis(
    actor: OrchestratorContext,
    error: str,
    release: str,
    robot: str,
    ip: str,
    context: str,
) -> dict:
    try:
        text = await adapters.run_release_change(
            error,
            release,
            context,
            ip,
            trigger=f"orchestrator:{actor.user_id}",
        )
    except Exception as exc:
        return {"release": release, "robot": robot or None, "analysis": None, "error": _failure(exc)}
    return {"release": release, "robot": robot or None, "analysis": text or None}


def _driver(robot: str) -> tuple[str, str]:
    """(script_id, ip) of the driver for a robot name, driver id, or IP."""
    ip = _robot_ip(robot)
    for script_id, script_ip in CATALOG:
        if script_ip == ip:
            return script_id, ip
    raise ValueError(f"{robot} has no driver; drivers: {', '.join(name for name, _ in CATALOG)}")


def _runs(script_id: str, *statuses: str) -> list[dict]:
    rows = [row for status in statuses for row in abr_runner.query_runs(_state(), script_id, status, limit=3)["runs"]]
    return sorted(rows, key=lambda row: row["created_at"], reverse=True)


def driver_state(robot: str) -> str:
    """Where a robot's driver loop is, or where it stopped: leg (forward or reverse), phase
    (launch, run, report, reset), launch step, the error it recorded, what a resume would do,
    and whether a driver process is running now. Call it before fix_driver or a resume."""
    from utils.checkpoint import describe_resume, load_checkpoint

    script_id, ip = _driver(robot)
    checkpoint = load_checkpoint(ip)
    running = _runs(script_id, "running", "queued")
    return _json({
        "script_id": script_id,
        "checkpoint": {k: v for k, v in (checkpoint or {}).items() if k != "traceback"} or None,
        "resume_would": describe_resume(checkpoint) if checkpoint else "no checkpoint; resume launches the forward protocol",
        "driver_running": running[0]["run_id"] if running else None,
    })


async def fix_driver(ctx: RunContextWrapper[OrchestratorContext], robot: str, error: str = "", run_id: str = "") -> str:
    """Deploy the driver agent on a robot's Playwright driver code (e.g. "abr2"). It explains
    the error and edits a private copy of the code; nothing changes until apply_driver_fix.
    Pass the error text the user pasted, or a registry run_id; with neither it uses the
    driver's latest failure. Takes a few minutes."""
    actor = _actor(ctx)
    _allow(actor.role, "developer", "operator", "admin")
    script_id, ip = _driver(robot)
    if not error.strip():
        rows = [abr_runner.get_run(_state(), run_id)] if run_id else _runs(script_id, "failed", "crashed", "timed_out")
        error = (rows[0].get("error_excerpt") or "") if rows else ""
    if not error.strip():
        from utils.checkpoint import load_checkpoint

        error = (load_checkpoint(ip) or {}).get("traceback") or ""
    if not error.strip():
        return json.dumps({"error": f"no error text for {robot}; ask the user to paste it"})
    return await _deploy(actor, "driver", robot, _driver_fix(actor, robot, script_id, ip, error))


async def _driver_fix(actor: OrchestratorContext, robot: str, script_id: str, ip: str, error: str) -> dict:
    try:
        fix = await adapters.run_driver_fix(script_id, ip, error, trigger=f"orchestrator:{actor.user_id}")
    except Exception as exc:
        return {"robot": robot, "error": _failure(exc)}
    body = fix["explanation"]
    if fix["diff"]:
        body += f"\n\n## Proposed change\n\n```diff\n{fix['diff']}```\n"
    out = {"robot": robot, **fix}
    artifact = _attach(actor, f"{robot} driver fix", body)
    out["artifact" if artifact else "artifact_error"] = artifact or "the fix could not be attached to the chat"
    return _clip(out)


async def apply_driver_fix(ctx: RunContextWrapper[OrchestratorContext], fix_id: str) -> str:
    """Write a fix proposed by fix_driver into the driver code. It takes effect the next time
    that driver starts; a running driver keeps its old code until restarted."""
    from abr_orchestrator import driver_fixes

    actor = _actor(ctx)
    _allow(actor.role, "developer", "operator", "admin")
    try:
        done = driver_fixes.apply(fix_id, _who(ctx))
    except ValueError as exc:
        return json.dumps({"error": str(exc)})
    _audit(actor, "apply_driver_fix", fix_id, ", ".join(done["files"]))
    running = _runs(done["script_id"], "running")
    done["takes_effect"] = (
        "after the running driver is restarted" if running else "the next time the driver starts"
    )
    return _json(done)


async def robot_protocols(ctx: RunContextWrapper[OrchestratorContext], robot: str) -> str:
    """Every protocol on a fleet robot (e.g. "abr6") as its touchscreen lists them: name and Date Added,
    newest first. Several protocols often share a name; the Date Added tells them apart."""
    import httpx2 as httpx

    from abr_orchestrator import robots_api

    async with httpx.AsyncClient() as client:
        return json.dumps(await robots_api.protocol_list(_robot_ip(robot), client))


async def build_custom_driver(ctx: RunContextWrapper[OrchestratorContext], robot: str, request: str) -> str:
    """Deploy the custom-driver agent to build a soak driver for a fleet robot (e.g. "abr6") from what the
    user asked: which protocols, the loop, setup taps, camera, and parameter values. Pass the request in the
    user's words. It saves the driver to the user's Custom drivers page, where they can edit or start it.
    It may tap through setup on the touchscreen to check, only when the robot is idle. Takes several minutes."""
    actor = _actor(ctx)
    _allow(actor.role, "developer", "operator", "admin")
    name = _fleet_robot(robot)
    return await _deploy(actor, "custom_driver", name, _custom_driver(actor, name, _robot_ip(name), request, _who(ctx)))


async def _custom_driver(actor: OrchestratorContext, robot: str, ip: str, request: str, by: str) -> dict:
    try:
        out = await adapters.run_custom_driver(
            robot, ip, request, owner=actor.user_id, by=by, allow_code=actor.role in ("developer", "admin"),
            trigger=f"orchestrator:{actor.user_id}",
        )
    except Exception as exc:
        return {"robot": robot, "error": _failure(exc)}
    if "error" in out:
        return _clip({"robot": robot, **out})
    driver = out["driver"]
    _audit(actor, "build_custom_driver", driver["driver_id"], driver["name"])
    source = json.dumps(driver["spec"], indent=2) if driver["kind"] == "spec" else driver["code"]
    body = (
        f"{out['explanation']}\n\n## Saved\n\n**{driver['name']}** is on your Custom drivers page. Start it from "
        f"{robot}'s card in Fleet.\n\n```{'json' if driver['kind'] == 'spec' else 'python'}\n{source}\n```\n"
    )
    result = {
        "robot": robot, "driver_id": driver["driver_id"], "name": driver["name"], "kind": driver["kind"],
        "script_id": driver["script_id"], "touchscreen": out["touchscreen"], "closed_runs": out["closed_runs"],
        "explanation": out["explanation"],
    }
    artifact = _attach(actor, f"{robot} custom driver · {driver['name']}", body, tags=[robot])
    result["artifact" if artifact else "artifact_error"] = artifact or "the driver could not be attached to the chat"
    return _clip(result)


async def fix_screen(ctx: RunContextWrapper[OrchestratorContext], robot: str, goal: str) -> str:
    """Deploy the screen agent on a robot's touchscreen with one goal, for example "make the
    Start run button visible". It dismisses modals, scrolls, and steps back. It never starts,
    resumes, or cancels a run. Refused while a driver runs on that robot: a running driver
    sends its own screen agents."""
    actor = _actor(ctx)
    _allow(actor.role, "operator", "admin")
    ip = _robot_ip(robot)
    busy = [script_id for script_id, script_ip in CATALOG if script_ip == ip and _runs(script_id, "running")]
    if busy:
        return json.dumps({"error": f"the {busy[0]} driver is running on {robot}; stop it first"})
    return await _deploy(actor, "screen", robot, _screen(actor, robot, ip, goal))


async def _screen(actor: OrchestratorContext, robot: str, ip: str, goal: str) -> dict:
    try:
        text = await adapters.run_screen(ip, goal, trigger=f"orchestrator:{actor.user_id}")
    except Exception as exc:
        return {"robot": robot, "error": _failure(exc)}
    _audit(actor, "fix_screen", robot, text)
    return _clip({"robot": robot, "result": text})


def list_schedules() -> str:
    """Recurring driver schedules: script_id, interval_s, and whether each is enabled."""
    return _json(abr_runner.list_schedules(_state()))


async def fleet_status(robot: str = "") -> str:
    """What robots are doing right now: live protocol runs from the robot's own HTTP API,
    its latest run, its current software (api_version from /health), and any registry driver process. Use this for "what's running" questions.
    Pass robot (e.g. "abr6") when the user asks about one robot to get only that robot's
    status; leave it empty for the whole fleet."""
    from abr_orchestrator import fleet, robots_api

    ip = _robot_ip(robot) if robot.strip() else None
    snap = robots_api.active_snapshot()
    if not snap:
        import httpx2 as httpx

        cache = robots_api.RobotCache()
        async with httpx.AsyncClient() as client:
            await cache.poll_once([ip] if ip else list(_known_robots().values()), client)
        snap = cache.snapshot()
    robots = [row for row in fleet.snapshot(_state(), snap) if ip is None or row["ip"] == ip]
    for row in robots:
        runs = row.pop("protocol_runs")
        row["live_runs"] = [run for run in runs if run["status"] == "live"]
        row["latest_run"] = runs[-1] if runs else None
    if ip:
        return _json(robots[0]) if robots else json.dumps({"error": f"{robot} is not in the fleet"})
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


async def get_robot_protocol(ctx: RunContextWrapper[OrchestratorContext], robot: str, run_id: str = "") -> str:
    """The protocol file a robot is running or ran, read off the robot and attached to the chat,
    where the user can read and download it. Returns its source too. run_id is a protocol run on that
    robot; leave it empty for the robot's current or latest run. Use it when asked for the running
    protocol, to download a protocol, or what a protocol does. Do not paste the whole source."""
    import httpx2 as httpx

    from abr_orchestrator import robots_api

    ip = _robot_ip(robot)
    cache = robots_api._active or robots_api.RobotCache()
    try:
        async with httpx.AsyncClient() as client:
            status = None
            if not run_id.strip():
                live = await cache.live(ip, client)
                if not live.get("reachable"):
                    return json.dumps({"error": f"{robot} did not answer"})
                if not live.get("run"):
                    return json.dumps({"error": f"{robot} has no protocol runs"})
                run_id, status = live["run"]["id"], live["run"]["robotStatus"]
            found = await cache.protocol_file(ip, run_id, client)
    except Exception as exc:
        return json.dumps({"error": _failure(exc)})
    source = found["source"].decode(errors="replace")
    name = next((name for name, known in ROBOTS.items() if known == ip), None) or _robot_name(ip)
    out = {
        "robot": name,
        "run_id": run_id,
        "run_status": status,
        "protocol": found["protocol_name"],
        "file": found["file"],
        "lines": source.count("\n") + 1,
        "source": source[:12000] + _MORE if len(source) > 12000 else source,
    }
    artifact = _attach(_actor(ctx), f"{name} · {found['protocol_name'] or found['file']}", source, found["file"])
    out["artifact" if artifact else "artifact_error"] = artifact or "the protocol could not be attached to the chat"
    return json.dumps(out)


def _fleet_robot(robot: str) -> str:
    key = robot.strip().lower()
    for name in _known_robots():
        if name.lower() == key:
            return name
    raise ValueError(f"{robot!r} is not in the fleet; known: {', '.join(sorted(_known_robots()))}")


def robot_notes(ctx: RunContextWrapper[OrchestratorContext], robot: str) -> str:
    """Every note this user saved about a fleet robot (e.g. "abr6"), newest first: quirks and history
    they want remembered. Notes may be out of date."""
    from abr_orchestrator import store

    return json.dumps(store.list_notes(_state(), _fleet_robot(robot), owner=_actor(ctx).user_id))


async def save_robot_note(ctx: RunContextWrapper[OrchestratorContext], robot: str, text: str) -> str:
    """Save a note about a fleet robot (e.g. "abr6") that this user and their later chats will see. Only for a
    confirmed, recurring quirk of that robot, in one short factual sentence; not for one-off events."""
    from abr_orchestrator import store

    actor = _actor(ctx)
    name = _fleet_robot(robot)
    note = store.add_note(_state(), name, text, actor.name or actor.user_id, source="agent", owner=actor.user_id)
    _audit(actor, "add_note", name, note["id"])
    return json.dumps(note)


class QuestionOption(BaseModel):
    id: str
    label: str


class Question(BaseModel):
    id: str
    prompt: str
    options: list[QuestionOption]
    allow_multiple: bool = False


async def ask_question(ctx: RunContextWrapper[OrchestratorContext], questions: list[Question], title: str = "") -> str:
    """Ask the user multiple-choice questions in a modal and wait for their answers. Use it only
    when you are blocked on a decision that is genuinely the user's to make and that the request,
    your tools, or a sensible default cannot settle; never to ask for confirmation (actions that need
    it already ask). Put every question in one call. Each question needs at least two options. The
    user can always type an Other answer or skip, so do not add other- or skip-like options.
    allow_multiple lets them pick several. If you recommend an option, put it first and end its label
    with "(Recommended)". Returns outcome "answered" with each question's selected_option_ids and any
    other text the user typed, or outcome "skipped": then go on with your best judgment and say so."""
    actor = _actor(ctx)
    reply, actor.answers = actor.answers, None
    if not isinstance(reply, dict) or reply.get("outcome") != "answered":
        return json.dumps({"outcome": "skipped"})
    given = {row.get("question_id"): row for row in reply.get("answers") or [] if isinstance(row, dict)}
    answers = []
    for question in questions:
        row = given.get(question.id) or {}
        known = {option.id for option in question.options}
        picked = [str(choice) for choice in row.get("selected_option_ids") or [] if str(choice) in known]
        answer = {"question_id": question.id, "selected_option_ids": picked if question.allow_multiple else picked[:1]}
        if other := str(row.get("other") or "").strip()[:1000]:
            answer["other"] = other
        answers.append(answer)
    return json.dumps({"outcome": "answered", "answers": answers})


_HIDDEN = {
    "manager": {"start_run", "cancel_run", "file_ticket", "fix_driver", "apply_driver_fix", "fix_screen", "build_custom_driver"},
    "developer": {"cancel_run", "fix_screen"},
}
_ALL = [
    function_tool(list_scripts),
    function_tool(start_run),
    function_tool(cancel_run, needs_approval=True),
    function_tool(get_run),
    function_tool(query_runs),
    function_tool(protocol_outcomes),
    function_tool(find_similar_failures),
    function_tool(read_summary),
    function_tool(summarize),
    function_tool(create_artifact),
    function_tool(file_ticket, needs_approval=True),
    function_tool(investigate_release_change),
    function_tool(list_schedules),
    function_tool(fleet_status),
    function_tool(get_robot_run),
    function_tool(get_robot_protocol),
    function_tool(driver_state),
    function_tool(fix_driver),
    function_tool(apply_driver_fix, needs_approval=True),
    function_tool(fix_screen, needs_approval=True),
    function_tool(robot_protocols),
    function_tool(build_custom_driver, needs_approval=True),
    function_tool(robot_notes),
    function_tool(save_robot_note, needs_approval=True),
    # The approval pause is what holds the run while the user answers in the modal.
    function_tool(ask_question, needs_approval=True),
]


def tools_for(role: str) -> list:
    if role not in _ROLES:
        raise ValueError(role)
    hidden = _HIDDEN.get(role, ())
    return [tool for tool in _ALL if tool.name not in hidden]
