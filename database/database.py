import sqlite3
from pathlib import Path
from database.db_setup import DB_PATH
import uuid

def get_conn():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con

def create_chat(title: str | None=None) -> str:
    chat_id = str(uuid.uuid64())
    with get_conn() as con:
        con.execute(
            "INSERT INTO chats (chat_id, title) VALUES (?, ?)",
            (chat_id, title)
        )
    return chat_id

def add_message(chat_id: str, role: str, content: str) -> None:
    with get_conn() as con:
        con.execute(
            "INSERT INTO messages (chat_id, role, content) VALUES (?, ?, ?)",
            (chat_id, role, content)
        )
        con.execute(
            "UPDATE chats SET updated_at = datetime('now') WHERE chat_id = ?",
            (chat_id,)
        )

def get_history(chat_id: str) -> list[dict]:
    with get_conn() as con:
        rows = con.execute(
            """
            SELECT role, content, created_at
            FROM messages
            WHERE chat_id = ?
            ORDER BY id ASC
            """,
            (chat_id,)
        ).fetchall()
    return [dict(row) for row in rows]

