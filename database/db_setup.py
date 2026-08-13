import sqlite3

DB_PATH = Path(__file__).parent / "chats.db"
def setup():
    con = sqlite3.connect("chats.db")
    cur = con.cursor()
    cur.exceutescript("""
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


