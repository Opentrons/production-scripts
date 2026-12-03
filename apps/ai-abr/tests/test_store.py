"""python tests/test_store.py"""

import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from abr_orchestrator import store
from abr_orchestrator.auth import AuthError, check_lock, clear_failures, record_failure, verify_password
from abr_orchestrator.store import StoreError, fold_chunks


class User:
    def __init__(self, id, role, name=None):
        self.id = id
        self.role = role
        self.name = name or id


def _recorded():
    return [
        {"type": "start", "messageId": "msg_1"},
        {"type": "text-start", "id": "t1"},
        {"type": "text-delta", "id": "t1", "delta": "Hello "},
        {"type": "text-delta", "id": "t1", "delta": "lab"},
        {"type": "text-end", "id": "t1"},
        {"type": "tool-input-available", "toolCallId": "c1", "toolName": "file_ticket", "input": {"run_id": "abc"}},
        {"type": "tool-approval-request", "toolCallId": "c1", "approvalId": "ap1"},
        {"type": "finish"},
    ]


def main():
    folded = fold_chunks(_recorded())
    assert folded == {
        "id": "msg_1",
        "role": "assistant",
        "parts": [
            {"type": "text", "text": "Hello lab"},
            {
                "type": "tool-file_ticket",
                "toolCallId": "c1",
                "state": "approval-requested",
                "input": {"run_id": "abc"},
                "approval": {"id": "ap1"},
            },
        ],
    }

    owner = User("ada", "developer", "Ada")
    other = User("ben", "operator", "Ben")
    manager = User("mia", "manager", "Mia")
    with tempfile.TemporaryDirectory() as raw:
        state = Path(raw)
        store.open_store(state)
        store.open_store(state)  # repeating is harmless
        con = sqlite3.connect(state / "orchestrator.db")
        assert con.execute("PRAGMA user_version").fetchone()[0] == len(store._MIGRATIONS)
        assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        columns = [row[1] for row in con.execute("PRAGMA table_info(conversations)")]
        con.close()
        assert columns == ["id", "title", "created_at", "updated_at", "robot", "owner_id", "agent"]

        conv = store.ensure_conversation(state, "conv-1", None, owner="ada")
        assert conv["title"] is None and conv["owner_id"] == "ada" and conv["robot"] is None

        # A chat's robot is fixed when it is created.
        assert store.ensure_conversation(state, "conv-robot", "abr4", owner="ada")["robot"] == "abr4"
        assert store.ensure_conversation(state, "conv-robot", "abr6", owner="ada")["robot"] == "abr4"
        assert [row["id"] for row in store.list_conversations(state, "abr4", owner="ada")] == ["conv-robot"]
        assert store.list_conversations(state, "abr6", owner="ada") == []
        store.delete_conversation(state, "conv-robot", owner="ada")
        store.save_user_message(
            state,
            conv,
            {"id": "u1", "role": "user", "parts": [{"type": "text", "text": "x" * 80}]},
        )
        again = store.ensure_conversation(state, "conv-1", None, owner="ada")
        assert again["title"] == "x" * 60
        store.save_user_message(
            state,
            again,
            {"id": "u2", "role": "user", "parts": [{"type": "text", "text": "second"}]},
        )
        assert store.ensure_conversation(state, "conv-1", None, owner="ada")["title"] == "x" * 60
        store.append_turn(state, again, _recorded())

        seen = store.messages_for(state, "conv-1", owner="ada")
        assert seen[0]["role"] == "user"
        assert seen[2]["parts"][0]["text"] == "Hello lab"
        assert [row["id"] for row in store.list_conversations(state, owner="ada")] == ["conv-1"]
        assert store.list_conversations(state, owner="ben") == []
        assert [row["id"] for row in store.list_conversations(state, owner=None)] == ["conv-1"]
        for denied in (
            lambda: store.messages_for(state, "missing", owner="ada"),
            lambda: store.messages_for(state, "conv-1", owner="ben"),
            lambda: store.rename_conversation(state, "conv-1", "mine now", owner="ben"),
            lambda: store.delete_conversation(state, "conv-1", owner="ben"),
            lambda: store.ensure_conversation(state, "conv-1", None, owner="ben"),
        ):
            try:
                denied()
            except StoreError as exc:
                assert exc.status == 404
            else:
                raise AssertionError("reached a chat that is not yours")
        store.rename_conversation(state, "conv-1", "Fleet week", owner="ada")
        assert store.ensure_conversation(state, "conv-1", None, owner="ada")["title"] == "Fleet week"

        class _State:
            def to_json(self):
                return {"marker": 1}

        class _Result:
            def to_state(self):
                return _State()

        class _Bad:
            def to_state(self):
                raise RuntimeError("nope")

        approval_id = store.save_pending(
            state, again, owner, _Result(), object(), "c1", "file_ticket", {"run_id": "abc"}
        )
        loaded, row = store.load_pending(state, approval_id, owner)
        assert loaded == {"marker": 1}
        assert row["tool_name"] == "file_ticket"
        try:
            store.load_pending(state, approval_id, manager)
        except StoreError as exc:
            assert exc.status == 403
        else:
            raise AssertionError("manager decided a ticket")
        decided = store.decide(state, approval_id, owner, True)
        assert decided["status"] == "approved"
        try:
            store.decide(state, approval_id, owner, True)
        except StoreError as exc:
            assert exc.status == 409
        else:
            raise AssertionError("decided twice")

        messages = store.messages_for(state, "conv-1", owner="ada")
        tool = messages[2]["parts"][1]
        assert tool["approval"]["approved"] is True
        assert tool["state"] == "approval-responded"

        cancel_id = store.save_pending(state, None, other, None, None, "run-1", "cancel_run", {"run_id": "run-1"})
        try:
            store.decide(state, cancel_id, owner, True)
        except StoreError as exc:
            assert exc.status == 403
        else:
            raise AssertionError("developer cancelled")
        assert store.decide(state, cancel_id, other, False)["status"] == "denied"

        dead = store.save_pending(state, again, owner, _Bad(), None, "c-dead", "file_ticket", {})
        assert store.expire_unrestorable(state) >= 1
        _state_json, dead_row = store.load_pending(state, dead, owner)
        assert dead_row["status"] == "expired"

        con = sqlite3.connect(state / "orchestrator.db")
        audits = con.execute("SELECT action, target FROM audit ORDER BY id").fetchall()
        con.close()
        assert ("approve", approval_id) in [(row[0], row[1]) for row in audits]
        assert ("deny", cancel_id) in [(row[0], row[1]) for row in audits]

        store.delete_conversation(state, "conv-1", owner="ada")
        try:
            store.messages_for(state, "conv-1", owner="ada")
        except StoreError as exc:
            assert exc.status == 404
        else:
            raise AssertionError("deleted conversation still readable")

        orphan = store.create_session_token(state, owner)
        assert store.user_for_session(state, orphan) is None, "no users row"
        store.drop_session(state, orphan)
        os.environ["ABR_DEFAULT_ROLE"] = "developer"
        try:
            ada = store.create_user(state, "Ada", "correct horse", " Ada L ")
        finally:
            os.environ.pop("ABR_DEFAULT_ROLE")
        token = store.create_session_token(state, ada)
        found = store.user_for_session(state, token)
        assert (found.id, found.name, found.role) == ("ada", "Ada L", "developer")
        con = sqlite3.connect(state / "orchestrator.db")
        session = con.execute("SELECT token, expires_at FROM sessions").fetchone()
        con.close()
        assert session[0] == hashlib.sha256(token.encode()).hexdigest()
        assert session[0] != token
        expires = datetime.fromisoformat(session[1])
        delta = expires - datetime.now(timezone.utc)
        assert timedelta(hours=7, minutes=50) < delta < timedelta(hours=8, minutes=10)
        store.drop_session(state, token)
        assert store.user_for_session(state, token) is None

        session_mod = store.sdk_session(state, "conv-1")
        assert type(session_mod).__name__ == "SQLiteSession"

        maria = store.create_user(state, "maria", "pipette-tips")
        assert (maria.name, maria.role) == ("maria", "operator")
        for username, password in (("MARIA", "pipette-tips"), ("ada", "whatever1")):
            try:
                store.create_user(state, username, password)
            except StoreError as exc:
                assert exc.status == 409
            else:
                raise AssertionError(f"{username} is taken regardless of case")
        for username, password in (("ab", "long enough"), ("no spaces", "long enough"), ("maria2", "short")):
            try:
                store.create_user(state, username, password)
            except AuthError as exc:
                assert exc.status == 400
            else:
                raise AssertionError(f"{username!r}/{password!r} is refused")
        con = sqlite3.connect(state / "orchestrator.db")
        stored = con.execute("SELECT password_hash FROM users WHERE id=?", (maria.id,)).fetchone()[0]
        con.close()
        assert stored.startswith("scrypt$") and "pipette-tips" not in stored
        assert store.user_for_login(state, " Maria ", "pipette-tips").id == "maria"
        assert store.user_for_login(state, "maria", "pipette-tipz") is None
        assert store.user_for_login(state, "nobody", "pipette-tips") is None
        assert not verify_password("x", "garbage")

        kept = store.create_session_token(state, maria)
        store.set_password(state, "maria", "new-tips-please")
        assert store.user_for_session(state, kept) is None, "a new password ends old sessions"
        assert store.user_for_login(state, "maria", "pipette-tips") is None
        assert store.user_for_login(state, "maria", "new-tips-please").id == maria.id

        key = "maria@1.2.3.4"
        for _ in range(5):
            check_lock(key)
            record_failure(key)
        try:
            check_lock(key)
        except AuthError as exc:
            assert exc.status == 429
        else:
            raise AssertionError("five failures lock the login")
        clear_failures(key)
        check_lock(key)


def upgrade_old_db():
    """A database from before versioning (conversations had user_id) keeps its chats, and the
    first account to register owns them."""
    with tempfile.TemporaryDirectory() as raw:
        state = Path(raw)
        con = sqlite3.connect(state / "orchestrator.db")
        for statement in store._MIGRATIONS[0]:
            con.execute(statement)
        con.execute("INSERT INTO conversations VALUES ('old', 'ada', 'Old chat', 't1', 't2')")
        con.execute("INSERT INTO ui_turns VALUES ('old', 1, 'user', '{\"role\": \"user\", \"parts\": []}', 't1')")
        con.commit()
        assert con.execute("PRAGMA user_version").fetchone()[0] == 0
        con.close()

        store.open_store(state)
        listed = store.list_conversations(state, owner=None)
        assert [(row["id"], row["title"], row["owner_id"]) for row in listed] == [("old", "Old chat", None)]
        store.add_note(state, "abr6", "old note", "Ada", owner=None)
        import abr_runner
        from abr_runner import automations

        abr_runner.init(state)
        automations.save_automation(state, {"name": "Old", "robots": ["abr1"]}, owner=None)

        store.create_user(state, "ada", "first-account")
        store.create_user(state, "ben", "second-account")
        assert [row["id"] for row in store.list_conversations(state, owner="ada")] == ["old"]
        assert store.list_conversations(state, owner="ben") == []
        assert [n["text"] for n in store.list_notes(state, "abr6", owner="ada")] == ["old note"]
        assert [a["name"] for a in automations.list_automations(state, owner="ada")] == ["Old"]
        assert automations.list_automations(state, owner="ben") == []

        assert len(store.messages_for(state, "old", owner="ada")) == 1
        store.delete_conversation(state, "old", owner="ada")  # foreign keys still line up
        assert store.list_conversations(state, owner=None) == []


def newer_db_is_refused():
    with tempfile.TemporaryDirectory() as raw:
        state = Path(raw)
        con = sqlite3.connect(state / "orchestrator.db")
        con.execute(f"PRAGMA user_version={len(store._MIGRATIONS) + 1}")
        con.close()
        try:
            store.open_store(state)
        except RuntimeError:
            pass
        else:
            raise AssertionError("opened a database from a newer version")


def artifact_tags():
    """Artifacts from before tags are tagged from their text; new ones on save."""
    with tempfile.TemporaryDirectory() as raw:
        state = Path(raw)
        con = sqlite3.connect(state / "orchestrator.db")
        for statements in store._MIGRATIONS[:5]:
            for statement in statements:
                con.execute(statement)
        con.execute("PRAGMA user_version=5")
        con.execute(
            "INSERT INTO artifacts VALUES ('old', 'c', 'Olink run', '| Robot | DVT2ABR6 |\nsee abr10', 'ada', 't1', NULL)"
        )
        con.commit()
        con.close()

        store.open_store(state)
        store.ensure_conversation(state, "c", None, owner="ada")
        assert store.list_artifacts(state, owner="ada")[0]["tags"] == ["abr10", "abr6"]
        store.save_artifact(state, "c", "abr1 summary", "# hi", "ada")
        store.save_artifact(state, "c", "Weekly", "abr14", "ada", tags=["abr2"])
        found = {row["title"]: row["tags"] for row in store.list_artifacts(state, owner="ada")}
        assert found == {"Olink run": ["abr10", "abr6"], "abr1 summary": ["abr1"], "Weekly": ["abr2"]}
        assert [row["title"] for row in store.list_artifacts(state, "dvt2", owner="ada")] == ["Olink run"]
        assert store.list_artifacts(state, owner="ben") == [], "artifacts follow their chat's owner"
        try:
            store.get_artifact(state, "old", owner="ben")
        except StoreError as exc:
            assert exc.status == 404
        else:
            raise AssertionError("read someone else's artifact")
        assert store.get_artifact(state, "old", owner="ada")["title"] == "Olink run"


def robot_notes():
    with tempfile.TemporaryDirectory() as raw:
        state = Path(raw)
        first = store.add_note(state, "abr6", "  Gripper jaw sticks after ~200 cycles \n", "Ada", owner="ada")
        assert first["id"].startswith("note_") and first["text"] == "Gripper jaw sticks after ~200 cycles"
        second = store.add_note(state, "abr6", "Deck slot C2 is shimmed", "Ada", source="agent", owner="ada")
        store.add_note(state, "abr4", "Other robot", "Ada", owner="ada")
        theirs = store.add_note(state, "abr6", "Ben's own note", "Ben", owner="ben")
        assert [n["id"] for n in store.list_notes(state, "abr6", owner="ada")] == [second["id"], first["id"]]
        assert [n["id"] for n in store.list_notes(state, "abr6", owner="ben")] == [theirs["id"]]
        edited = store.update_note(state, first["id"], "abr6", " Jaw sticks after ~150 cycles ", owner="ada")
        assert edited["text"] == "Jaw sticks after ~150 cycles" and edited["updated_at"] > edited["created_at"]
        for call, status in (
            (lambda: store.add_note(state, "abr6", "x" * 2001, "Ada", owner="ada"), 400),
            (lambda: store.update_note(state, first["id"], "abr6", " ", owner="ada"), 400),
            (lambda: store.update_note(state, first["id"], "abr4", "wrong robot", owner="ada"), 404),
            (lambda: store.delete_note(state, first["id"], "abr4", owner="ada"), 404),
            (lambda: store.update_note(state, first["id"], "abr6", "not yours", owner="ben"), 404),
            (lambda: store.delete_note(state, first["id"], "abr6", owner="ben"), 404),
        ):
            try:
                call()
            except StoreError as exc:
                assert exc.status == status
            else:
                raise AssertionError("bad note change went through")
        store.delete_note(state, first["id"], "abr6", owner="ada")
        assert [n["id"] for n in store.list_notes(state, "abr6", owner="ada")] == [second["id"]]


def agent_chats():
    from database import database

    with tempfile.TemporaryDirectory() as raw:
        os.environ["ABR_STATE_DIR"] = raw
        try:
            chat_id = database.create_chat(title="Jira ticket")
            database.add_message(chat_id, "user", "file it")
            database.add_message(chat_id, "assistant", "filed")
            assert [(m["role"], m["content"]) for m in database.get_history(chat_id)] == [
                ("user", "file it"),
                ("assistant", "filed"),
            ]
            try:
                database.add_message("no-such-chat", "user", "x")
            except sqlite3.IntegrityError:
                pass
            else:
                raise AssertionError("message saved without a chat")
            assert (Path(raw) / "orchestrator.db").is_file()
        finally:
            del os.environ["ABR_STATE_DIR"]


if __name__ == "__main__":
    main()
    upgrade_old_db()
    newer_db_is_refused()
    artifact_tags()
    robot_notes()
    agent_chats()
    print("ok")
