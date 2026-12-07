"""python tests/test_fleet.py"""

import os
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abr_runner
from abr_orchestrator import agents_catalog, fleet
from abr_runner.runner import ROBOTS


STDOUT = """\
Successfully collected abr6's logs
summary file: summaries/Olink Target 96 48 v3 Deck Safe 2026-10-05 12-02-15.md
https://opentrons.atlassian.net/browse/RQA-42
RQA-42
RQA-7
"""


def main():
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        state = root / "state"
        os.environ["ABR_REPO"] = str(root)
        os.environ["ABR_STATE_DIR"] = str(state)
        protocol = root / "protocol_runs"
        protocol.mkdir()
        (protocol / "abr6.py").write_text(
            'START_PROTOCOL = "Olink Target 96/ 48 v3 Deck Safe"\n'
            'REVERSE_PROTOCOL = "Reverse Olink Target 96/48 v3 Deck"\n'
        )
        summaries = root / "sandbox" / "summaries"
        summaries.mkdir(parents=True)
        name = "Olink Target 96 48 v3 Deck Safe 2026-10-05 12-02-15.md"
        (summaries / name).write_text("# done\n")

        abr_runner.init(state)
        running = abr_runner.enqueue(state, "abr7", requested_by="test")
        queued = abr_runner.enqueue(state, "abr14", requested_by="test")
        finished = abr_runner.enqueue(state, "abr7", requested_by="test")
        old = abr_runner.enqueue(state, "abr7", requested_by="test")
        now = datetime.now(timezone.utc)
        long_ago = (now - timedelta(days=30)).isoformat()
        con = sqlite3.connect(state / "registry.db")
        con.execute(
            "UPDATE runs SET status='running', started_at=? WHERE run_id=?",
            (now.isoformat(), running),
        )
        finished_row = abr_runner.get_run(state, finished)
        run_dir = Path(finished_row["run_dir"])
        run_dir.mkdir(parents=True)
        (run_dir / "stdout.log").write_text(STDOUT)
        (run_dir / "stderr.log").write_text("\n".join(f"line {i}" for i in range(10)) + "\n")
        con.execute(
            "UPDATE runs SET status='succeeded', started_at=?, finished_at=?, error_excerpt=? WHERE run_id=?",
            (now.isoformat(), now.isoformat(), "boom\nmore", finished),
        )
        con.execute(
            "UPDATE runs SET status='failed', created_at=?, finished_at=? WHERE run_id=?",
            (long_ago, long_ago, old),
        )
        old_dir = Path(abr_runner.get_run(state, old)["run_dir"])
        old_dir.mkdir(parents=True)
        (old_dir / "stdout.log").write_text("https://opentrons.atlassian.net/browse/RQA-999\n")
        for index in range(3):
            con.execute(
                "INSERT INTO run_events (run_id, ts, type, payload) VALUES (?,?, 'heartbeat', ?)",
                (running, now.isoformat(), '{"n": %s}' % index),
            )
        con.commit()
        con.close()

        snap = fleet.snapshot(state)
        assert [robot["robot"] for robot in snap] == list(ROBOTS)
        assert next(robot for robot in snap if robot["robot"] == "abr9")["drivers"] == ["abr9"]
        assert next(robot for robot in snap if robot["robot"] == "Ultima")["drivers"] == []
        assert not any("dvt10" in robot["drivers"] for robot in snap)
        assert next(robot for robot in snap if robot["robot"] == "abr14")["drivers"] == ["abr14"]
        shared = [robot for robot in snap if robot["ip"] == "10.14.19.71"]
        assert len(shared) == 1
        assert shared[0]["robot"] == "abr7"
        assert shared[0]["drivers"] == ["abr7"]
        assert shared[0]["active_driver"]["run_id"] == running
        assert shared[0]["active_driver"]["status"] == "running"
        assert shared[0]["last_finished"]["run_id"] == finished
        assert shared[0]["last_finished"]["error_excerpt"] == "boom"
        assert shared[0]["tickets_7d"] == ["RQA-42", "RQA-7"]
        assert queued

        before = (now - timedelta(hours=1)).isoformat()
        later = (now + timedelta(milliseconds=1)).isoformat().replace("+00:00", "Z")
        time.sleep(0.01)
        protocol_runs = {
            ROBOTS["abr7"]: {
                "reachable": True,
                "runs": [
                    {"id": "manual-1", "protocolName": "Hand run", "status": "completed", "createdAt": before},
                    {"id": "robot-1", "protocolName": "Olink", "status": "live", "createdAt": later},
                ],
            }
        }
        every = fleet.all_runs(state, protocol_runs)
        by_id = {row["id"]: row for row in every}
        assert by_id["robot-1"]["driver_run_id"] == running
        assert by_id["robot-1"]["driver"] == "abr7"
        assert by_id["manual-1"]["driver_run_id"] is None
        assert by_id["manual-1"]["kind"] == "robot"
        assert running not in by_id
        assert by_id[queued]["kind"] == "driver"
        assert by_id[old]["kind"] == "driver"
        assert every[0]["id"] == "robot-1"
        assert every[-1]["id"] == old
        driven = fleet.robot_runs_for(state, running, protocol_runs)
        assert driven["robot"] == "abr7"
        assert [row["id"] for row in driven["runs"]] == ["robot-1"]
        assert fleet.robot_runs_for(state, queued, protocol_runs)["runs"] == []

        markers = fleet.parse_markers(run_dir / "stdout.log", run_id=finished)
        assert markers["summaries"] == ["Olink Target 96 48 v3 Deck Safe 2026-10-05 12-02-15.md"]
        assert markers["tickets"] == ["RQA-42", "RQA-7"]
        assert markers["logs_collected"] == 1
        assert fleet.parse_markers(run_dir / "stdout.log", run_id=finished) is markers

        logs = fleet.run_logs(state, finished, "stdout", 400)
        assert "RQA-7" in logs["text"]
        assert logs["logs_collected"] == 1
        err = fleet.run_logs(state, finished, "stderr", 3)
        assert err["text"].splitlines() == ["line 7", "line 8", "line 9"]

        events = fleet.run_events(state, running)
        heartbeats = [event for event in events if event["type"] == "heartbeat"]
        assert len(heartbeats) == 1
        assert heartbeats[0]["count"] == 3
        assert heartbeats[0]["last_sample"]["n"] == 2
        assert any(event["type"] == "enqueued" for event in events)

        found = fleet.list_summaries(state, robot="abr6")
        assert found[0]["name"] == name
        assert found[0]["robot"] == "abr6"
        assert fleet.list_summaries(state, robot="10.14.19.114")[0]["robot"] == "abr6"
        assert fleet.list_summaries(state, robot="abr1") == []
        assert fleet.list_summaries(state, since="2026-10-06") == []
        assert fleet.read_summary_file(name) == "# done\n"
        for bad in ("../secret.md", "nested/file.md", "foo..bar.md"):
            try:
                fleet.read_summary_file(bad)
            except ValueError:
                pass
            else:
                raise AssertionError(bad)

        con = sqlite3.connect(state / "registry.db")
        cols = {row[1] for row in con.execute("PRAGMA table_info(agent_invocations)")}
        if "pid" not in cols:
            con.execute("ALTER TABLE agent_invocations ADD COLUMN pid INTEGER")
        stamp = datetime.now(timezone.utc).isoformat()
        con.execute(
            "INSERT INTO agent_invocations (agent, trigger, status, started_at, pid) VALUES (?,?,?,?,?)",
            ("error_jira", "post_run_hook", "started", stamp, 2_147_483_647),
        )
        con.execute(
            "INSERT INTO agent_invocations (agent, trigger, status, started_at, pid) VALUES (?,?,?,?,?)",
            ("summary", "driver", "started", stamp, os.getpid()),
        )
        con.commit()
        con.close()
        catalog = agents_catalog.catalog(state)
        by_name = {agent["name"]: agent for agent in catalog["agents"]}
        assert set(by_name) == {
            "orchestrator",
            "summary",
            "jira",
            "error",
            "release_change",
            "dashboard",
            "screen",
            "driver",
            "general",
            "custom_driver",
        }
        assert by_name["error"]["availability"] == "Not connected to the loop"
        assert by_name["release_change"]["model"] == "openai.gpt-6.1-sol"
        assert by_name["custom_driver"]["model"] == "openai.gpt-6.1-terra"
        assert by_name["jira"]["counts_24h"]["total"] == 1
        assert by_name["jira"]["instances"][0]["status"] == "Stopped unexpectedly"
        assert agents_catalog.invocations(state, "jira")["invocations"][0]["agent"] == "jira"
        assert any(row["agent"] == "summary" and row["alive"] for row in agents_catalog.running(state))


if __name__ == "__main__":
    main()
