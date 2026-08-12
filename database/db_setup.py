import sqlite3


def setup():
    con = sqlite3.connect("chats.db")
    cur = con.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS chats (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT, user_chat TEXT, model_response TEXT, chat_created_at TEXT)")
    con.commit()
    con.close()

setup()
