import sqlite3

def setup():
    con = sqlite3.connect("chats.db")
    cur = con.cursor()
    