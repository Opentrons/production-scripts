"""Static agent catalog merged with live registry rows."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

_FALLBACK_MODEL = "openai.gpt-5.6-luna"
_MODEL_NOTE = "agent.agent_model could not be loaded; catalog uses openai.gpt-5.6-luna"

_STATIC = (
    {
        "name": "orchestrator",
        "display": "ABR Orchestrator",
        "purpose": "Answers questions, runs tools",
        "availability": "enabled",
        "reason": None,
        "trigger": "user chat",
    },
    {
        "name": "summary",
        "display": "Summary agent",
        "purpose": "Writes a summary after a completed protocol run",
        "availability": "enabled",
        "reason": None,
        "trigger": "after a completed protocol run",
    },
    {
        "name": "jira",
        "display": "Jira agent",
        "purpose": "Files a bug after a protocol error",
        "availability": "enabled",
        "reason": None,
        "trigger": "after a protocol error",
    },
    {
        "name": "error",
        "display": "Error agent",
        "purpose": "Diagnoses failures",
        "availability": "Not connected to the loop",
        "reason": "nothing calls agent_runner.error_agent yet; protocol errors are ticketed by the Jira agent",
        "trigger": "not connected",
    },
    {
        "name": "release_change",
        "display": "Release-change agent",
        "purpose": "Relates a release runtime/test error to commits and diffs",
        "availability": "enabled",
        "reason": None,
        "trigger": "known release plus a direct subsystem symptom or relevant release change",
    },
    {
        "name": "dashboard",
        "display": "Dashboard agent",
        "purpose": "Taps the display until it is the dashboard; respawned until it gets there",
        "availability": "enabled",
        "reason": None,
        "trigger": "after a protocol run, until the screen is the dashboard",
    },
    {
        "name": "screen",
        "display": "Screen agent",
        "purpose": "Makes a launch control the driver waits for visible again",
        "availability": "enabled",
        "reason": None,
        "trigger": "a launch step that does not appear, or the orchestrator",
    },
    {
        "name": "driver",
        "display": "Driver agent",
        "purpose": "Explains a driver error and proposes a fix to the Playwright driver code",
        "availability": "enabled",
        "reason": None,
        "trigger": "orchestrator chat; applied only after approval",
    },
    {
        "name": "custom_driver",
        "display": "Custom driver agent",
        "purpose": "Builds a custom soak driver from a request, after GPT 6.1 Luna turns it into a brief",
        "availability": "enabled",
        "reason": None,
        "trigger": "orchestrator chat",
    },
    {
        "name": "general",
        "display": "General agent",
        "purpose": "Manual touchscreen commands",
        "availability": "enabled",
        "reason": None,
        "trigger": "manual touchscreen commands",
    },
)


def _normalize(name: str) -> str:
    if name == "error_jira":
        return "jira"
    return name


def _agent_model() -> tuple[str, str | None]:
    try:
        from agent import agent_model

        return agent_model.get(), None
    except Exception:
        pass
    return _FALLBACK_MODEL, _MODEL_NOTE


def _orchestrator_model() -> str:
    try:
        from abr_orchestrator.model import load_config

        return load_config().model_id
    except Exception:
        return "unconfigured"


# Agents that pin their own model rather than the shared sub-agent one.
_PINNED = {"release_change": "gpt-6.1-sol", "custom_driver": "gpt-6.1-terra"}


def _pinned_model(name: str) -> str:
    try:
        from agent import agent_model

        return agent_model.on_host(_PINNED[name])
    except Exception:
        return "openai." + _PINNED[name]


def _alive(pid) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _registry(state_dir: Path):
    path = Path(state_dir) / "registry.db"
    if not path.is_file():
        return None
    uri = "file:" + path.resolve().as_posix() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def _columns(con, table: str) -> set[str]:
    try:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
    except sqlite3.Error:
        return set()


def _rows(state_dir: Path) -> list[dict]:
    con = _registry(Path(state_dir))
    if con is None:
        return []
    try:
        cols = _columns(con, "agent_invocations")
        if "agent" not in cols:
            return []
        wanted = [
            name
            for name in (
                "id",
                "run_id",
                "agent",
                "trigger",
                "status",
                "started_at",
                "finished_at",
                "output_ref",
                "robot_ip",
                "chat_id",
                "pid",
                "detail",
            )
            if name in cols
        ]
        rows = []
        for row in con.execute(f"SELECT {', '.join(wanted)} FROM agent_invocations"):
            item = {key: row[key] for key in row.keys()}
            item["agent"] = _normalize(item.get("agent") or "")
            rows.append(item)
        return rows
    except sqlite3.Error:
        return []
    finally:
        con.close()


def _instance(row: dict) -> dict:
    alive = _alive(row.get("pid"))
    status = row.get("status")
    if status == "started" and not alive:
        status = "Stopped unexpectedly"
    return {
        "id": row.get("id"),
        "agent": row.get("agent"),
        "status": status,
        "alive": alive and row.get("status") == "started",
        "robot_ip": row.get("robot_ip"),
        "pid": row.get("pid"),
        "trigger": row.get("trigger"),
        "started_at": row.get("started_at"),
        "run_id": row.get("run_id"),
        "detail": row.get("detail"),
    }


def running(state_dir: Path) -> list[dict]:
    return [_instance(row) for row in _rows(state_dir) if row.get("status") == "started" and _alive(row.get("pid"))]


def catalog(state_dir: Path) -> dict:
    model, note = _agent_model()
    orchestrator_model = _orchestrator_model()
    rows = _rows(state_dir)
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    counts: dict[str, dict[str, int]] = {}
    instances: dict[str, list[dict]] = {}
    for row in rows:
        name = row["agent"]
        if (row.get("started_at") or "") >= cutoff:
            bucket = counts.setdefault(name, {})
            status = row.get("status") or "unknown"
            bucket[status] = bucket.get(status, 0) + 1
            bucket["total"] = bucket.get("total", 0) + 1
        if row.get("status") == "started":
            instances.setdefault(name, []).append(_instance(row))
    agents = []
    for spec in _STATIC:
        name = spec["name"]
        model_id = (
            orchestrator_model
            if name == "orchestrator"
            else _pinned_model(name)
            if name in _PINNED
            else model
        )
        agents.append(
            {
                **spec,
                "model": model_id,
                "counts_24h": counts.get(name, {"total": 0}),
                "instances": instances.get(name, []),
            }
        )
    return {"agents": agents, "model_note": note}


def invocations(state_dir: Path, name: str, since: str | None = None, cursor: str | None = None, limit: int = 50) -> dict:
    wanted = {_normalize(name)}
    if wanted == {"jira"}:
        wanted.add("error_jira")
    rows = [row for row in _rows(state_dir) if row.get("agent") in wanted or _normalize(row.get("agent") or "") in wanted]
    if since:
        rows = [row for row in rows if (row.get("started_at") or "") >= since]
    rows.sort(key=lambda row: (row.get("started_at") or "", row.get("id") or 0), reverse=True)
    if cursor:
        started, _, raw_id = cursor.rpartition("|")
        try:
            cursor_id = int(raw_id)
        except ValueError:
            cursor_id = 0
        rows = [
            row
            for row in rows
            if (row.get("started_at") or "") < started
            or ((row.get("started_at") or "") == started and (row.get("id") or 0) < cursor_id)
        ]
    page = rows[:limit]
    for row in page:
        row["agent"] = _normalize(row.get("agent") or "")
    next_cursor = None
    if len(rows) > limit and page:
        last = page[-1]
        next_cursor = f"{last.get('started_at')}|{last.get('id')}"
    return {"invocations": page, "cursor": next_cursor}
