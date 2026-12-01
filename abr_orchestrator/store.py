"""Chats, approvals, audit, and session cookies.

The file is ``<ABR_STATE_DIR>/orchestrator.db``, separate from ``registry.db``.
It holds every chat and the accounts that own them:

* ``users`` / ``sessions``: accounts and their login cookies.
* ``conversations`` / ``ui_turns``: the web chat, one owner each. A function that takes
  ``owner`` only sees that user's rows; ``owner=None`` is for internal callers.
* ``chats`` / ``messages``: prompts and replies from the headless agents
  (summary, jira, dashboard, general), written through ``database.database``.

The schema is versioned with ``PRAGMA user_version``. To change it, append a
migration to ``_MIGRATIONS``; never edit an existing one.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger("abr_orchestrator.store")

# Each migration is a list of statements, run in one transaction. A callable step gets (con, state_dir).
_MIGRATIONS: list[list] = [
    # 1: the original schema. Databases that predate versioning already have it.
    [
        """CREATE TABLE IF NOT EXISTS conversations (
          id TEXT PRIMARY KEY,
          user_id TEXT NOT NULL,
          title TEXT,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS ui_turns (
          conversation_id TEXT NOT NULL REFERENCES conversations(id),
          seq INTEGER NOT NULL,
          role TEXT NOT NULL,
          chunks_json TEXT NOT NULL,
          created_at TEXT NOT NULL,
          PRIMARY KEY (conversation_id, seq)
        )""",
        """CREATE TABLE IF NOT EXISTS approvals (
          approval_id TEXT PRIMARY KEY,
          conversation_id TEXT,
          tool_call_id TEXT,
          tool_name TEXT NOT NULL,
          input_json TEXT NOT NULL,
          requested_by TEXT NOT NULL,
          required_roles TEXT NOT NULL,
          state_blob TEXT,
          status TEXT NOT NULL,
          decided_by TEXT,
          decided_at TEXT,
          created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS audit (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          ts TEXT NOT NULL,
          user_id TEXT NOT NULL,
          role TEXT NOT NULL,
          action TEXT NOT NULL,
          target TEXT NOT NULL,
          result TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS sessions (
          token TEXT PRIMARY KEY,
          user_id TEXT NOT NULL,
          role TEXT NOT NULL,
          name TEXT,
          expires_at TEXT NOT NULL
        )""",
    ],
    # 2: chats are one shared pool. Rebuild conversations without user_id.
    [
        """CREATE TABLE conversations_new (
          id TEXT PRIMARY KEY,
          title TEXT,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        )""",
        "INSERT INTO conversations_new SELECT id, title, created_at, updated_at FROM conversations",
        "DROP TABLE conversations",
        "ALTER TABLE conversations_new RENAME TO conversations",
        "CREATE INDEX IF NOT EXISTS idx_conversations_updated ON conversations(updated_at)",
    ],
    # 3: chats from the headless agents, moved here from database/chats.db.
    [
        """CREATE TABLE IF NOT EXISTS chats (
          chat_id TEXT PRIMARY KEY,
          title TEXT,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        )""",
        """CREATE TABLE IF NOT EXISTS messages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          chat_id TEXT NOT NULL REFERENCES chats(chat_id),
          role TEXT NOT NULL,
          content TEXT NOT NULL,
          created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )""",
        "CREATE INDEX IF NOT EXISTS idx_messages_chat_id ON messages(chat_id)",
    ],
    # 4: documents the assistant attaches to a chat (summaries, reports).
    [
        """CREATE TABLE IF NOT EXISTS artifacts (
          id TEXT PRIMARY KEY,
          conversation_id TEXT NOT NULL,
          title TEXT NOT NULL,
          content TEXT NOT NULL,
          created_by TEXT NOT NULL,
          created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_artifacts_conversation ON artifacts(conversation_id)",
    ],
    # 5: an artifact with a filename is a source file (a protocol), shown and downloaded as-is.
    ["ALTER TABLE artifacts ADD COLUMN filename TEXT"],
    # 6: robots an artifact is about, a JSON list of fleet names. Existing rows are tagged from their text.
    [
        "ALTER TABLE artifacts ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'",
        lambda con, state_dir: _backfill_tags(con, state_dir),
    ],
    # 7: the fleet robot a chat is about. NULL is a general chat.
    ["ALTER TABLE conversations ADD COLUMN robot TEXT"],
    # 8: notes people (or the agent, once approved) keep about a fleet robot, by robot name.
    [
        """CREATE TABLE IF NOT EXISTS robot_notes (
          id TEXT PRIMARY KEY,
          robot TEXT NOT NULL,
          text TEXT NOT NULL,
          created_by TEXT NOT NULL,
          source TEXT NOT NULL DEFAULT 'user',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_robot_notes_robot ON robot_notes(robot)",
    ],
    # 9: accounts. The id is the lowercased username, which never changes; name is for display.
    # Sessions now name a row here, so sessions from the old token users are dropped.
    [
        """CREATE TABLE IF NOT EXISTS users (
          id TEXT PRIMARY KEY,
          name TEXT NOT NULL,
          password_hash TEXT NOT NULL,
          role TEXT NOT NULL DEFAULT 'operator',
          prefs TEXT NOT NULL DEFAULT '{}',
          created_at TEXT NOT NULL
        )""",
        "DELETE FROM sessions",
    ],
    # 10: chats and notes belong to a user. Artifacts belong to their chat's owner. NULL rows
    # predate accounts and go to the first user who registers.
    [
        "ALTER TABLE conversations ADD COLUMN owner_id TEXT",
        "ALTER TABLE robot_notes ADD COLUMN owner_id TEXT",
        "CREATE INDEX IF NOT EXISTS idx_conversations_owner ON conversations(owner_id, updated_at)",
        "CREATE INDEX IF NOT EXISTS idx_robot_notes_owner ON robot_notes(owner_id, robot)",
    ],
    # 11: the agent a chat talks to. NULL is the orchestrator; "custom_driver" builds custom drivers.
    ["ALTER TABLE conversations ADD COLUMN agent TEXT"],
]

_SESSION_HOURS = 8


class StoreError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _uid(user) -> str:
    return user["id"] if isinstance(user, dict) else user.id


def _role(user) -> str:
    return user["role"] if isinstance(user, dict) else user.role


def _uname(user) -> str:
    if isinstance(user, dict):
        return user.get("name") or user["id"]
    return getattr(user, "name", None) or user.id


def _label(user) -> str:
    return f"{_uid(user)} ({_role(user)})"


def _connect(state_dir: Path) -> sqlite3.Connection:
    path = Path(state_dir)
    path.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path / "orchestrator.db", timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def _migrate(con: sqlite3.Connection, state_dir: Path) -> None:
    # Foreign keys off so a migration can rebuild a parent table; it cannot be
    # toggled inside a transaction.
    con.execute("PRAGMA foreign_keys=OFF")
    try:
        # The version is read under the write lock so two processes starting
        # together (service and runner) cannot both apply the same migration.
        con.execute("BEGIN IMMEDIATE")
        try:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version > len(_MIGRATIONS):
                raise RuntimeError(
                    f"orchestrator.db is schema v{version}, newer than this code (v{len(_MIGRATIONS)})"
                )
            for number, statements in enumerate(_MIGRATIONS[version:], start=version + 1):
                for statement in statements:
                    if callable(statement):
                        statement(con, state_dir)
                    else:
                        con.execute(statement)
                con.execute(f"PRAGMA user_version={number}")
            if con.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("orchestrator.db failed its foreign key check after migrating")
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.execute("PRAGMA foreign_keys=ON")


_ready: set[Path] = set()
_ready_lock = threading.Lock()


def open_store(state_dir: Path) -> None:
    """Create the database if needed and bring its schema up to date. Safe to repeat."""
    db_file = Path(state_dir) / "orchestrator.db"
    with _ready_lock:
        if db_file in _ready and db_file.exists():
            return
        con = _connect(state_dir)
        try:
            _migrate(con, state_dir)
        finally:
            con.close()
        _ready.add(db_file)


def _db(state_dir: Path) -> sqlite3.Connection:
    open_store(state_dir)
    return _connect(state_dir)


def connection(state_dir: Path) -> sqlite3.Connection:
    """An initialised connection. The caller closes it."""
    return _db(state_dir)


def _row(row) -> dict:
    return {key: row[key] for key in row.keys()}


def _conv_id(conv) -> str | None:
    if conv is None:
        return None
    if isinstance(conv, dict):
        return conv.get("id")
    return getattr(conv, "id", None)


def required_roles_for(name: str) -> list[str]:
    if name in ("file_ticket", "build_custom_driver"):
        return ["developer", "operator", "admin"]
    if name in ("save_robot_note", "ask_question"):
        return ["manager", "developer", "operator", "admin"]
    return ["operator", "admin"]


def _user_message_text(message: dict) -> str:
    parts = message.get("parts") or message.get("content") or []
    bits = []
    for part in parts:
        if isinstance(part, dict) and part.get("type") == "text":
            bits.append(part.get("text") or "")
    if not bits and isinstance(message.get("text"), str):
        return message["text"]
    return "".join(bits)


def ensure_conversation(state_dir: Path, conv_id: str, robot: str | None, *, owner: str, agent: str | None = None) -> dict:
    """The robot and agent are only set when the chat is created; a chat never moves to another robot.
    The client picks the id, so an id that is someone else's chat is not found."""
    if not conv_id or not isinstance(conv_id, str) or len(conv_id) > 200:
        raise StoreError("bad conversation id", 400)
    now = _now()
    con = _db(state_dir)
    try:
        con.execute(
            "INSERT OR IGNORE INTO conversations (id, title, created_at, updated_at, robot, owner_id, agent) VALUES (?,NULL,?,?,?,?,?)",
            (conv_id, now, now, robot, owner, agent),
        )
        row = con.execute("SELECT * FROM conversations WHERE id=? AND owner_id=?", (conv_id, owner)).fetchone()
    finally:
        con.close()
    if row is None:
        raise StoreError("not found", 404)
    return _row(row)


def _touch(con, conv_id: str, now: str) -> None:
    con.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now, conv_id))


def _next_seq(con, conv_id: str) -> int:
    row = con.execute(
        "SELECT COALESCE(MAX(seq), 0) + 1 FROM ui_turns WHERE conversation_id=?",
        (conv_id,),
    ).fetchone()
    return int(row[0])


def save_user_message(state_dir: Path, conv: dict, ui_message: dict) -> None:
    conv_id = _conv_id(conv)
    now = _now()
    text = _user_message_text(ui_message if isinstance(ui_message, dict) else {})
    con = _db(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        seq = _next_seq(con, conv_id)
        con.execute(
            "INSERT INTO ui_turns (conversation_id, seq, role, chunks_json, created_at) VALUES (?,?,?,?,?)",
            (conv_id, seq, "user", json.dumps(ui_message, default=str), now),
        )
        row = con.execute("SELECT title FROM conversations WHERE id=?", (conv_id,)).fetchone()
        if row is not None and not row["title"] and text.strip():
            con.execute(
                "UPDATE conversations SET title=?, updated_at=? WHERE id=?",
                (placeholder_title(text), now, conv_id),
            )
        else:
            _touch(con, conv_id, now)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def append_turn(state_dir: Path, conv, chunks: list[dict]) -> None:
    conv_id = _conv_id(conv)
    if not conv_id or not chunks:
        return
    now = _now()
    con = _db(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        seq = _next_seq(con, conv_id)
        con.execute(
            "INSERT INTO ui_turns (conversation_id, seq, role, chunks_json, created_at) VALUES (?,?,?,?,?)",
            (conv_id, seq, "assistant", json.dumps(chunks, default=str), now),
        )
        _touch(con, conv_id, now)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def fold_chunks(chunks: list[dict]) -> dict:
    """Fold one assistant stream into a UIMessage."""
    message_id = ""
    texts: dict[str, str] = {}
    reasoning: dict[str, str] = {}
    tools: dict[str, dict] = {}
    order: list[tuple] = []
    for part in chunks:
        if not isinstance(part, dict):
            continue
        kind = part.get("type")
        if kind == "start" and part.get("messageId"):
            message_id = part["messageId"]
        elif kind in {"text-start", "text-delta", "text-end"}:
            tid = part.get("id") or "text"
            if tid not in texts:
                texts[tid] = ""
                order.append(("text", tid))
            if kind == "text-delta":
                texts[tid] += part.get("delta") or ""
        elif kind in {"reasoning-start", "reasoning-delta", "reasoning-end"}:
            rid = part.get("id") or "reasoning"
            if rid not in reasoning:
                reasoning[rid] = ""
                order.append(("reasoning", rid))
            if kind == "reasoning-delta":
                reasoning[rid] += part.get("delta") or ""
        elif kind in {
            "tool-input-start",
            "tool-input-delta",
            "tool-input-available",
            "tool-output-available",
            "tool-output-error",
            "tool-output-denied",
            "tool-approval-request",
        }:
            cid = part.get("toolCallId") or ""
            tool = tools.get(cid)
            if tool is None:
                tool = {
                    "type": f"tool-{part.get('toolName') or 'unknown'}",
                    "toolCallId": cid,
                    "state": "input-streaming",
                }
                tools[cid] = tool
                order.append(("tool", cid))
            if part.get("toolName"):
                tool["type"] = f"tool-{part['toolName']}"
            if kind == "tool-input-delta":
                tool["_args"] = tool.get("_args", "") + (part.get("inputTextDelta") or "")
            elif kind == "tool-input-available":
                if tool["state"] == "input-streaming":
                    tool["state"] = "input-available"
                tool["input"] = part.get("input")
                tool.pop("_args", None)
            elif kind == "tool-output-available":
                tool["state"] = "output-available"
                tool["output"] = part.get("output")
                if part.get("truncated"):
                    tool["truncated"] = True
            elif kind == "tool-output-error":
                tool["state"] = "output-error"
                tool["errorText"] = part.get("errorText") or ""
            elif kind == "tool-output-denied":
                tool["state"] = "output-denied"
            elif kind == "tool-approval-request":
                if tool["state"] in {"input-streaming", "input-available"}:
                    tool["state"] = "approval-requested"
                approval = tool.setdefault("approval", {})
                approval["id"] = part.get("approvalId")
        elif kind in {"error", "abort"} or (isinstance(kind, str) and kind.startswith("data-")):
            order.append(("raw", part))
    parts = []
    for kind, key in order:
        if kind == "text":
            parts.append({"type": "text", "text": texts[key]})
        elif kind == "reasoning":
            parts.append({"type": "reasoning", "text": reasoning[key]})
        elif kind == "tool":
            tool = dict(tools[key])
            raw_args = tool.pop("_args", None)
            if "input" not in tool and raw_args:
                try:
                    tool["input"] = json.loads(raw_args)
                except json.JSONDecodeError:
                    tool["input"] = raw_args
            parts.append(tool)
        else:
            parts.append(key)
    return {"id": message_id, "role": "assistant", "parts": parts}


def _apply_approval_outcomes(messages: list[dict], approvals: list[dict]) -> None:
    by_call = {row["tool_call_id"]: row for row in approvals if row.get("tool_call_id")}
    for message in messages:
        for part in message.get("parts") or []:
            if not isinstance(part, dict):
                continue
            row = by_call.get(part.get("toolCallId"))
            if row is None:
                continue
            approval = part.setdefault("approval", {})
            approval["id"] = row["approval_id"]
            status = row["status"]
            if status == "approved":
                approval["approved"] = True
            elif status in {"denied", "expired"}:
                approval["approved"] = False
            if status == "expired":
                approval["expired"] = True
            if part.get("state") == "approval-requested" and status in {"approved", "denied", "expired"}:
                part["state"] = "approval-responded" if status == "approved" else "output-denied"


def get_conversation(state_dir: Path, conv_id: str, *, owner: str | None) -> dict:
    con = _db(state_dir)
    try:
        row = con.execute(
            "SELECT * FROM conversations WHERE id=? AND (? IS NULL OR owner_id=?)", (conv_id, owner, owner)
        ).fetchone()
    finally:
        con.close()
    if row is None:
        raise StoreError("not found", 404)
    return _row(row)


def messages_for(state_dir: Path, conv_id: str, *, owner: str | None) -> list[dict]:
    get_conversation(state_dir, conv_id, owner=owner)
    con = _db(state_dir)
    try:
        turns = con.execute(
            "SELECT role, chunks_json FROM ui_turns WHERE conversation_id=? ORDER BY seq",
            (conv_id,),
        ).fetchall()
        approvals = [
            _row(row)
            for row in con.execute(
                "SELECT * FROM approvals WHERE conversation_id=?",
                (conv_id,),
            )
        ]
    finally:
        con.close()
    messages = []
    for turn in turns:
        payload = json.loads(turn["chunks_json"])
        if turn["role"] == "user":
            if isinstance(payload, dict):
                payload.setdefault("role", "user")
                messages.append(payload)
            else:
                messages.append({"role": "user", "parts": payload})
        else:
            messages.append(fold_chunks(payload if isinstance(payload, list) else []))
    _apply_approval_outcomes(messages, approvals)
    return messages


def list_conversations(state_dir: Path, robot: str | None = None, *, owner: str | None) -> list[dict]:
    con = _db(state_dir)
    try:
        rows = con.execute(
            "SELECT * FROM conversations WHERE (? IS NULL OR robot=?) AND (? IS NULL OR owner_id=?)"
            " ORDER BY updated_at DESC, id DESC",
            (robot, robot, owner, owner),
        )
        return [_row(row) for row in rows]
    finally:
        con.close()


def placeholder_title(text: str) -> str:
    return text.strip()[:60]


def auto_title(state_dir: Path, conv_id: str, placeholder: str, title: str) -> bool:
    con = _db(state_dir)
    try:
        cur = con.execute(
            "UPDATE conversations SET title=? WHERE id=? AND title=?",
            (title, conv_id, placeholder),
        )
        con.commit()
        return cur.rowcount > 0
    finally:
        con.close()


def rename_conversation(state_dir: Path, conv_id: str, title: str, *, owner: str | None) -> None:
    get_conversation(state_dir, conv_id, owner=owner)
    con = _db(state_dir)
    try:
        con.execute(
            "UPDATE conversations SET title=?, updated_at=? WHERE id=?",
            (title, _now(), conv_id),
        )
    finally:
        con.close()


def robot_tags(state_dir: Path, text: str) -> list[str]:
    """Fleet robots named in text. "abr6" matches "DVT2ABR6" (a robot's own hostname) but not "abr60"."""
    from abr_orchestrator.fleet import robot_ips

    return sorted(
        name
        for name in robot_ips(state_dir)
        if re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z0-9])", text, re.IGNORECASE)
    )


def _backfill_tags(con: sqlite3.Connection, state_dir: Path) -> None:
    for row in con.execute("SELECT id, title, content FROM artifacts").fetchall():
        tags = robot_tags(state_dir, f"{row['title']}\n{row['content']}")
        con.execute("UPDATE artifacts SET tags=? WHERE id=?", (json.dumps(tags), row["id"]))


def save_artifact(
    state_dir: Path,
    conv_id: str,
    title: str,
    content: str,
    created_by: str,
    filename: str | None = None,
    tags: list[str] | None = None,
) -> dict:
    """Store a document for a chat: markdown, or with filename a source file. Returns the small
    reference the UI renders as a card. Without tags, the robots named in it are the tags."""
    ref = {"id": f"art_{uuid.uuid4().hex[:12]}", "title": (title or "").strip()[:120] or "Document"}
    if filename:
        ref["filename"] = filename
    if tags is None:
        tags = robot_tags(state_dir, f"{ref['title']}\n{content}")
    con = _db(state_dir)
    try:
        con.execute(
            "INSERT INTO artifacts (id, conversation_id, title, content, created_by, created_at, filename, tags)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (ref["id"], conv_id, ref["title"], content, created_by, _now(), filename, json.dumps(sorted(set(tags)))),
        )
    finally:
        con.close()
    return ref


def list_artifacts(state_dir: Path, q: str = "", *, owner: str) -> list[dict]:
    """The owner's artifacts (those of their chats), newest first, without content. q matches the title or content."""
    like = f"%{q.strip()}%"
    con = _db(state_dir)
    try:
        rows = con.execute(
            "SELECT a.id, a.conversation_id, a.title, a.filename, a.created_by, a.created_at, a.tags,"
            " c.title AS conversation_title FROM artifacts a JOIN conversations c ON c.id = a.conversation_id"
            " WHERE c.owner_id=? AND (a.title LIKE ? OR a.content LIKE ?) ORDER BY a.created_at DESC",
            (owner, like, like),
        ).fetchall()
    finally:
        con.close()
    return [{**_row(row), "tags": json.loads(row["tags"])} for row in rows]


def get_artifact(state_dir: Path, artifact_id: str, *, owner: str) -> dict:
    con = _db(state_dir)
    try:
        row = con.execute(
            "SELECT a.* FROM artifacts a JOIN conversations c ON c.id = a.conversation_id WHERE a.id=? AND c.owner_id=?",
            (artifact_id, owner),
        ).fetchone()
    finally:
        con.close()
    if row is None:
        raise StoreError("not found", 404)
    return _row(row)


def _note_text(text) -> str:
    text = text.strip() if isinstance(text, str) else ""
    if not 1 <= len(text) <= 2000:
        raise StoreError("a note is 1 to 2000 characters", 400)
    return text


def list_notes(state_dir: Path, robot: str, *, owner: str) -> list[dict]:
    """The owner's notes, newest first. Notes outlive the robot's place in the fleet; re-adding it brings them back."""
    con = _db(state_dir)
    try:
        rows = con.execute(
            "SELECT * FROM robot_notes WHERE robot=? AND owner_id=? ORDER BY created_at DESC, id DESC", (robot, owner)
        ).fetchall()
    finally:
        con.close()
    return [_row(row) for row in rows]


def add_note(state_dir: Path, robot: str, text: str, created_by: str, source: str = "user", *, owner: str) -> dict:
    now = _now()
    note = {
        "id": f"note_{uuid.uuid4().hex[:12]}",
        "robot": robot,
        "text": _note_text(text),
        "created_by": created_by,
        "source": source,
        "created_at": now,
        "updated_at": now,
        "owner_id": owner,
    }
    con = _db(state_dir)
    try:
        con.execute(
            "INSERT INTO robot_notes (id, robot, text, created_by, source, created_at, updated_at, owner_id)"
            " VALUES (?,?,?,?,?,?,?,?)",
            tuple(note.values()),
        )
    finally:
        con.close()
    return note


def update_note(state_dir: Path, note_id: str, robot: str, text: str, *, owner: str) -> dict:
    text = _note_text(text)
    con = _db(state_dir)
    try:
        cur = con.execute(
            "UPDATE robot_notes SET text=?, updated_at=? WHERE id=? AND robot=? AND owner_id=?",
            (text, _now(), note_id, robot, owner),
        )
        if not cur.rowcount:
            raise StoreError("not found", 404)
        return _row(con.execute("SELECT * FROM robot_notes WHERE id=?", (note_id,)).fetchone())
    finally:
        con.close()


def delete_note(state_dir: Path, note_id: str, robot: str, *, owner: str) -> None:
    con = _db(state_dir)
    try:
        cur = con.execute("DELETE FROM robot_notes WHERE id=? AND robot=? AND owner_id=?", (note_id, robot, owner))
    finally:
        con.close()
    if not cur.rowcount:
        raise StoreError("not found", 404)


def delete_conversation(state_dir: Path, conv_id: str, *, owner: str | None) -> None:
    get_conversation(state_dir, conv_id, owner=owner)
    con = _db(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM ui_turns WHERE conversation_id=?", (conv_id,))
        con.execute("DELETE FROM approvals WHERE conversation_id=?", (conv_id,))
        con.execute("DELETE FROM artifacts WHERE conversation_id=?", (conv_id,))
        con.execute("DELETE FROM conversations WHERE id=?", (conv_id,))
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _state_blob(result_or_state_json):
    try:
        obj = result_or_state_json
        if obj is None:
            return None
        if hasattr(obj, "to_state"):
            obj = obj.to_state()
        if hasattr(obj, "to_json"):
            obj = obj.to_json()
        if obj is None:
            return None
        if isinstance(obj, str):
            return obj
        return json.dumps(obj, default=str)
    except Exception as exc:
        logger.warning("could not serialize approval state: %s", type(exc).__name__)
        return None


def save_pending(state_dir, conv, user, result_or_state_json, item, call_id, name, args) -> str:
    del item  # the serialized RunState is the resume handle; the call id finds the interruption
    approval_id = uuid.uuid4().hex
    roles = required_roles_for(name)
    payload = args if isinstance(args, (dict, list)) else {"value": args}
    now = _now()
    con = _db(state_dir)
    try:
        con.execute(
            """
            INSERT INTO approvals (
                approval_id, conversation_id, tool_call_id, tool_name, input_json,
                requested_by, required_roles, state_blob, status, created_at
            ) VALUES (?,?,?,?,?,?,?,?, 'pending', ?)
            """,
            (
                approval_id,
                _conv_id(conv),
                call_id,
                name,
                json.dumps(payload, default=str),
                _label(user),
                json.dumps(roles),
                _state_blob(result_or_state_json),
                now,
            ),
        )
    finally:
        con.close()
    return approval_id


def _approval_row(row) -> dict:
    found = _row(row)
    try:
        found["input"] = json.loads(found.get("input_json") or "{}")
    except json.JSONDecodeError:
        found["input"] = {}
    try:
        found["required_roles"] = json.loads(found.get("required_roles") or "[]")
    except json.JSONDecodeError:
        found["required_roles"] = []
    return found


def _load_row(con, approval_id: str) -> dict:
    row = con.execute("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)).fetchone()
    if row is None:
        raise StoreError("not found", 404)
    return _approval_row(row)


def _may_decide(user, row: dict) -> None:
    if _role(user) not in (row.get("required_roles") or []):
        raise StoreError("not allowed to decide this approval", 403)


def load_pending(state_dir, approval_id: str, user):
    con = _db(state_dir)
    try:
        row = _load_row(con, approval_id)
    finally:
        con.close()
    _may_decide(user, row)
    blob = row.get("state_blob")
    if not blob:
        return None, row
    try:
        return json.loads(blob), row
    except json.JSONDecodeError:
        return blob, row


def decide(state_dir, approval_id: str, user, approved: bool) -> dict:
    con = _db(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        row = _load_row(con, approval_id)
        _may_decide(user, row)
        if row["status"] != "pending":
            raise StoreError("already decided", 409)
        status = "approved" if approved else "denied"
        now = _now()
        con.execute(
            "UPDATE approvals SET status=?, decided_by=?, decided_at=? WHERE approval_id=?",
            (status, _uid(user), now, approval_id),
        )
        con.commit()
        row["status"] = status
        row["decided_by"] = _uid(user)
        row["decided_at"] = now
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    audit(state_dir, user, "approve" if approved else "deny", approval_id, row.get("tool_name"))
    return row


def expire_unrestorable(state_dir) -> int:
    """Pending rows that cannot be resumed become expired."""
    con = _db(state_dir)
    try:
        cur = con.execute("UPDATE approvals SET status='expired' WHERE status='pending' AND state_blob IS NULL")
        return cur.rowcount
    finally:
        con.close()


def audit(state_dir, user, action: str, target: str, result) -> None:
    con = _db(state_dir)
    try:
        con.execute(
            "INSERT INTO audit (ts, user_id, role, action, target, result) VALUES (?,?,?,?,?,?)",
            (_now(), _uid(user), _role(user), action, str(target), None if result is None else str(result)),
        )
    finally:
        con.close()


def sdk_session(state_dir, conversation_id: str):
    """Agents SDK session. Constructor verified for openai-agents 0.21.1."""
    from agents.memory.sqlite_session import SQLiteSession

    open_store(state_dir)
    path = Path(state_dir) / "orchestrator.db"
    return SQLiteSession(str(conversation_id), path)


def _user(row):
    from abr_orchestrator.auth import User

    prefs = json.loads(row["prefs"]) if "prefs" in row.keys() else {}
    return User(id=row["id"], name=row["name"], role=row["role"], prefs=prefs)


_PIN_KINDS, _MAX_PINS = ("robot", "chat"), 200


def _clean_prefs(patch) -> dict:
    """The known preference keys from a request, or StoreError naming the bad one."""
    if not isinstance(patch, dict) or set(patch) - {"locale", "pins"}:
        raise StoreError("prefs may only set locale and pins", 400)
    if "locale" in patch and patch["locale"] not in ("en", "zh-CN"):
        raise StoreError("locale must be en or zh-CN", 400)
    pins = patch.get("pins", {})
    if not isinstance(pins, dict) or set(pins) - set(_PIN_KINDS) or not all(
        isinstance(ids, list) and len(ids) <= _MAX_PINS and all(isinstance(i, str) and 0 < len(i) <= 200 for i in ids)
        for ids in pins.values()
    ):
        raise StoreError(f"pins is {{robot|chat: [id, ...]}}, at most {_MAX_PINS} each", 400)
    return patch


def set_name(state_dir, user_id: str, name) -> str:
    name = name.strip() if isinstance(name, str) else ""
    if not 0 < len(name) <= 80:
        raise StoreError("name must be 1-80 characters", 400)
    con = _db(state_dir)
    try:
        con.execute("UPDATE users SET name=? WHERE id=?", (name, user_id))
        con.commit()
    finally:
        con.close()
    return name


def update_prefs(state_dir, user_id: str, patch) -> dict:
    """Merge top-level keys into the user's prefs; pins replaces the lists it names."""
    patch = _clean_prefs(patch)
    con = _db(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        prefs = json.loads(con.execute("SELECT prefs FROM users WHERE id=?", (user_id,)).fetchone()["prefs"])
        prefs.update({key: value for key, value in patch.items() if key != "pins"})
        if "pins" in patch:
            prefs["pins"] = {**prefs.get("pins", {}), **patch["pins"]}
        con.execute("UPDATE users SET prefs=? WHERE id=?", (json.dumps(prefs), user_id))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    return prefs


def create_user(state_dir, username: str, password: str, name: str = ""):
    from abr_orchestrator import auth

    username = username.strip().lower()
    auth.check_new(username, password)
    row = {
        "id": username,
        "name": name.strip()[:80] or username,
        "password_hash": auth.hash_password(password),
        "role": auth.default_role(),
        "created_at": _now(),
    }
    con = _db(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT INTO users (id, name, password_hash, role, created_at) VALUES (?,?,?,?,?)", tuple(row.values()))
        first = con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        if first:
            for table in ("conversations", "robot_notes"):
                con.execute(f"UPDATE {table} SET owner_id=? WHERE owner_id IS NULL", (username,))
        con.execute("COMMIT")
    except BaseException as exc:
        con.execute("ROLLBACK")
        if isinstance(exc, sqlite3.IntegrityError):
            raise StoreError("that username is taken", 409) from None
        raise
    finally:
        con.close()
    if first:
        from abr_runner.automations import claim_unowned

        # ponytail: a separate database, so not in the transaction above; a crash between the two leaves automations unowned.
        claim_unowned(state_dir, username)
    return _user(row)


def user_for_login(state_dir, username: str, password: str):
    from abr_orchestrator import auth

    con = _db(state_dir)
    try:
        row = con.execute("SELECT * FROM users WHERE id=?", (username.strip().lower(),)).fetchone()
    finally:
        con.close()
    ok = auth.verify_password(password, row["password_hash"] if row else None)
    return _user(row) if ok else None


def set_password(state_dir, username: str, password: str) -> None:
    """Also ends every session of that user."""
    from abr_orchestrator import auth

    username = username.strip().lower()
    auth.check_new(username, password)
    con = _db(state_dir)
    try:
        if not con.execute("UPDATE users SET password_hash=? WHERE id=?", (auth.hash_password(password), username)).rowcount:
            raise StoreError(f"no user {username!r}", 404)
        con.execute("DELETE FROM sessions WHERE user_id=?", (username,))
    finally:
        con.close()


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session_token(state_dir, user) -> str:
    raw = uuid.uuid4().hex + uuid.uuid4().hex
    expires = (datetime.now(timezone.utc) + timedelta(hours=_SESSION_HOURS)).isoformat()
    con = _db(state_dir)
    try:
        con.execute(
            "INSERT INTO sessions (token, user_id, role, name, expires_at) VALUES (?,?,?,?,?)",
            (_digest(raw), _uid(user), _role(user), _uname(user), expires),
        )
    finally:
        con.close()
    return raw


def user_for_session(state_dir, token: str):
    if not token:
        return None
    con = _db(state_dir)
    try:
        row = con.execute(
            "SELECT s.token, s.expires_at, u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token=?",
            (_digest(token),),
        ).fetchone()
        if row is None:
            return None
        try:
            expires = datetime.fromisoformat(row["expires_at"])
        except ValueError:
            expires = datetime.now(timezone.utc)
        if expires <= datetime.now(timezone.utc):
            con.execute("DELETE FROM sessions WHERE token=?", (row["token"],))
            return None
        return _user(row)
    finally:
        con.close()


def drop_session(state_dir, token: str) -> None:
    if not token:
        return
    con = _db(state_dir)
    try:
        con.execute("DELETE FROM sessions WHERE token=?", (_digest(token),))
    finally:
        con.close()
