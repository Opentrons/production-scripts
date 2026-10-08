import uuid
from contextlib import closing

from abr_orchestrator import store
from abr_runner.runner import _state


def get_conn():
    return store.connection(_state())


def create_chat(title: str | None = None) -> str:
    chat_id = str(uuid.uuid4())
    with closing(get_conn()) as con:
        con.execute("INSERT INTO chats (chat_id, title) VALUES (?, ?)", (chat_id, title))
    return chat_id


def add_message(chat_id: str, role: str, content: str) -> None:
    with closing(get_conn()) as con:
        con.execute("BEGIN IMMEDIATE")
        try:
            con.execute(
                "INSERT INTO messages (chat_id, role, content) VALUES (?, ?, ?)",
                (chat_id, role, content),
            )
            con.execute("UPDATE chats SET updated_at = datetime('now') WHERE chat_id = ?", (chat_id,))
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise


def get_history(chat_id: str) -> list[dict]:
    with closing(get_conn()) as con:
        rows = con.execute(
            "SELECT role, content, created_at FROM messages WHERE chat_id = ? ORDER BY id ASC",
            (chat_id,),
        ).fetchall()
    return [dict(row) for row in rows]
