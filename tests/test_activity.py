"""python tests/test_activity.py"""

import asyncio
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abr_runner
from agent.activity import finish_invocation, recorded, start_invocation


def _rows(state: Path):
    con = sqlite3.connect(state / "registry.db")
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute("SELECT * FROM agent_invocations ORDER BY id")]
    finally:
        con.close()


def _versions(state: Path) -> list[int]:
    con = sqlite3.connect(state / "registry.db")
    try:
        return [row[0] for row in con.execute("SELECT version FROM schema_version ORDER BY version")]
    finally:
        con.close()


MIGRATIONS = sorted(int(path.name[:3]) for path in (ROOT / "abr_runner" / "migrations").glob("*.sql"))


def _columns(state: Path) -> set[str]:
    con = sqlite3.connect(state / "registry.db")
    try:
        return {row[1] for row in con.execute("PRAGMA table_info(agent_invocations)")}
    finally:
        con.close()


async def _ok_and_failed(state: Path):
    os.environ["ABR_STATE_DIR"] = str(state)
    os.environ.pop("ABR_AGENT_TRIGGER", None)
    run_id = abr_runner.enqueue(state, "abr1", requested_by="test")
    os.environ["ABR_RUN_ID"] = run_id
    async with recorded("summary", "10.14.19.116", trigger="driver") as rec:
        assert rec is not None
        rec["output_ref"] = "summaries/demo.md"
        rec["chat_id"] = "chat-9"
    row = _rows(state)[-1]
    assert row["status"] == "succeeded"
    assert row["output_ref"] == "summaries/demo.md"
    assert row["chat_id"] == "chat-9"
    assert row["run_id"] == run_id
    assert row["robot_ip"] == "10.14.19.116"
    assert row["pid"] == os.getpid()
    assert row["trigger"] == "driver"

    try:
        async with recorded("jira", "10.14.19.65") as rec:
            raise RuntimeError("boom-ticket")
    except RuntimeError:
        pass
    failed = _rows(state)[-1]
    assert failed["status"] == "failed"
    assert failed["agent"] == "jira"
    assert "boom-ticket" in failed["output_ref"]
    assert failed["run_id"] == run_id

    before = len(_rows(state))
    async with recorded("summary", trigger="post_run_hook") as rec:
        assert rec is None
    os.environ["ABR_AGENT_TRIGGER"] = "post_run_hook"
    async with recorded("error") as rec:
        assert rec is None
    os.environ.pop("ABR_AGENT_TRIGGER", None)
    assert len(_rows(state)) == before

    row_id = start_invocation("orchestrator", "user:ada", "10.14.19.71")
    assert isinstance(row_id, int)
    finish_invocation(row_id, True, "turn")
    done = _rows(state)[-1]
    assert done["status"] == "succeeded" and done["output_ref"] == "turn"
    assert done["trigger"] == "user:ada" and done["run_id"] == run_id
    assert start_invocation("summary", "post_run_hook") is None
    finish_invocation(None, False)


async def _missing_db(empty: Path):
    os.environ["ABR_STATE_DIR"] = str(empty)
    os.environ.pop("ABR_RUN_ID", None)
    os.environ.pop("ABR_AGENT_TRIGGER", None)
    ran = False
    async with recorded("summary", "10.0.0.1") as rec:
        ran = True
        assert rec is None
    assert ran
    assert start_invocation("summary", "driver") is None
    finish_invocation(1, False, "x")

    os.environ.pop("ABR_STATE_DIR", None)
    async with recorded("jira") as rec:
        assert rec is None


def _upgrade(state: Path):
    state.mkdir()
    db = state / "registry.db"
    con = sqlite3.connect(db)
    con.executescript((ROOT / "abr_runner" / "migrations" / "001_init.sql").read_text())
    con.execute("INSERT INTO schema_version (version) VALUES (1)")
    con.commit()
    cols = {row[1] for row in con.execute("PRAGMA table_info(agent_invocations)")}
    assert "robot_ip" not in cols and "pid" not in cols
    con.close()
    abr_runner.recover(state)
    abr_runner.init(state)
    cols = _columns(state)
    assert {"robot_ip", "chat_id", "pid", "detail"} <= cols
    assert _versions(state) == MIGRATIONS
    con = sqlite3.connect(db)
    try:
        assert con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' AND name='agent_inv_status_idx'"
        ).fetchone()
    finally:
        con.close()
    abr_runner.init(state)
    assert _versions(state) == MIGRATIONS


def _dead_pid(state: Path):
    os.environ["ABR_STATE_DIR"] = str(state)
    con = sqlite3.connect(state / "registry.db")
    now = "2026-10-07T00:00:00+00:00"
    con.execute(
        "INSERT INTO agent_invocations (agent, trigger, status, started_at, pid) VALUES (?,?,?,?,?)",
        ("summary", "driver", "started", now, 2_000_000_000),
    )
    con.execute(
        "INSERT INTO agent_invocations (agent, trigger, status, started_at, pid) VALUES (?,?,?,?,?)",
        ("jira", "driver", "started", now, os.getpid()),
    )
    con.execute(
        "INSERT INTO agent_invocations (agent, trigger, status, started_at) VALUES (?,?,?,?)",
        ("error", "driver", "started", now),
    )
    con.commit()
    con.close()
    abr_runner.recover(state)
    rows = {row["agent"]: row for row in _rows(state)}
    assert rows["summary"]["status"] == "failed"
    assert rows["summary"]["output_ref"] == "process ended"
    assert rows["jira"]["status"] == "started"
    assert rows["error"]["status"] == "started"


def _old_columns(state: Path):
    bare = state / "old.db"
    con = sqlite3.connect(bare)
    con.execute(
        "CREATE TABLE agent_invocations ("
        "id INTEGER PRIMARY KEY, run_id TEXT, agent TEXT, trigger TEXT, status TEXT,"
        " started_at TEXT, finished_at TEXT, output_ref TEXT)"
    )
    con.commit()
    con.close()
    os.environ["ABR_STATE_DIR"] = str(state)
    # Point the recorder at a directory whose registry is the old file.
    old_dir = state / "legacy"
    old_dir.mkdir()
    bare.replace(old_dir / "registry.db")
    os.environ["ABR_STATE_DIR"] = str(old_dir)
    os.environ.pop("ABR_AGENT_TRIGGER", None)

    async def _go():
        async with recorded("summary", "10.0.0.9") as rec:
            assert rec is None

    asyncio.run(_go())


def main():
    with tempfile.TemporaryDirectory() as raw:
        base = Path(raw)
        fresh = base / "fresh"
        fresh.mkdir()
        abr_runner.init(fresh)
        assert _versions(fresh) == MIGRATIONS
        asyncio.run(_ok_and_failed(fresh))
        asyncio.run(_missing_db(base / "empty"))
        (base / "empty").mkdir(exist_ok=True)
        upgraded = base / "v1"
        _upgrade(upgraded)
        _dead_pid(fresh)
        _old_columns(base)
    print("ok")


if __name__ == "__main__":
    main()
