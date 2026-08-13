import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "chats.db"


def setup():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS chats (
            chat_id   TEXT PRIMARY KEY,
            title     TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS messages (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id    TEXT NOT NULL,
            role       TEXT NOT NULL,
            content    TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (chat_id) REFERENCES chats(chat_id)
        );
        CREATE INDEX IF NOT EXISTS idx_messages_chat_id
            ON messages(chat_id);
    """)
    con.commit()
    con.close()


if __name__ == "__main__":
    setup()
