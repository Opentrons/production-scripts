"""Record deployed-agent runs in registry.db. Never breaks the caller."""

from __future__ import annotations

import contextlib
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

_detail_at: dict[int, float] = {}


def _db() -> Path | None:
    state = os.environ.get("ABR_STATE_DIR")
    path = Path(state) / "registry.db" if state else None
    return path if path and path.exists() else None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def start_invocation(agent: str, trigger: str | None = None, robot_ip: str = "") -> int | None:
    """Insert a started row. None when recording is skipped or the DB cannot take it."""
    try:
        trigger = trigger or os.environ.get("ABR_AGENT_TRIGGER", "driver")
        path = _db()
        if trigger == "post_run_hook" or path is None:
            return None
        run_id = os.environ.get("ABR_RUN_ID") or None
        with sqlite3.connect(path, timeout=5) as con:
            cur = con.execute(
                "INSERT INTO agent_invocations (run_id, agent, trigger, status, started_at,"
                " robot_ip, pid) VALUES (?,?,?,?,?,?,?)",
                (run_id, agent, trigger, "started", _now(), robot_ip, os.getpid()),
            )
            return cur.lastrowid
    except sqlite3.Error:
        return None


def finish_invocation(row_id: int | None, ok: bool, output_ref: str | None = None) -> None:
    """Mark a row succeeded or failed. No-op when the row or the DB is missing."""
    _detail_at.pop(row_id, None) if row_id else None
    path = _db()
    if not row_id or path is None:
        return
    try:
        with sqlite3.connect(path, timeout=5) as con:
            con.execute(
                "UPDATE agent_invocations SET status=?, finished_at=?, output_ref=? WHERE id=?",
                ("succeeded" if ok else "failed", _now(), output_ref, row_id),
            )
    except sqlite3.Error:
        return


def note_detail(row_id: int | None, line: str) -> None:
    """Store the latest progress line, at most once a second. Never raises."""
    if not row_id or not line:
        return
    try:
        now = time.monotonic()
        if now - _detail_at.get(row_id, 0.0) < 1:
            return
        _detail_at[row_id] = now
        path = _db()
        if path is None:
            return
        with sqlite3.connect(path, timeout=5) as con:
            con.execute(
                "UPDATE agent_invocations SET detail=? WHERE id=?",
                (line[:500], row_id),
            )
    except sqlite3.Error:
        return


def _set_chat_id(row_id: int, chat_id: str) -> None:
    path = _db()
    if path is None or not chat_id:
        return
    try:
        with sqlite3.connect(path, timeout=5) as con:
            con.execute(
                "UPDATE agent_invocations SET chat_id=? WHERE id=?",
                (chat_id, row_id),
            )
    except sqlite3.Error:
        return


@contextlib.asynccontextmanager
async def recorded(agent: str, robot_ip: str = "", trigger: str | None = None):
    row_id = start_invocation(agent, trigger, robot_ip)
    if row_id is None:
        yield None
        return
    holder = {"output_ref": None, "chat_id": None, "id": row_id}
    ok = True
    try:
        yield holder
    except BaseException as exc:
        ok = False
        holder["output_ref"] = str(exc)[:500]
        _detail_at.pop(row_id, None)
        note_detail(row_id, f"{type(exc).__name__}: {exc}")
        raise
    finally:
        finish_invocation(row_id, ok, holder.get("output_ref"))
        chat_id = holder.get("chat_id")
        if chat_id:
            _set_chat_id(row_id, chat_id)
