"""python tests/test_tools.py"""

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abr_runner
from abr_runner import runner

_ALL = {
    "list_scripts",
    "start_run",
    "cancel_run",
    "get_run",
    "query_runs",
    "compare_runs",
    "metric_trend",
    "find_similar_failures",
    "read_summary",
    "summarize",
    "file_ticket",
    "list_schedules",
}
_IP = "10.14.19.116"


def _raises(fn, exc):
    try:
        fn()
    except exc:
        return
    raise AssertionError(exc.__name__)


def main():
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        os.environ["ABR_STATE_DIR"] = str(tmp)
        assert runner._state() == tmp
        assert "agent.agent_runner" not in sys.modules

        import abr_orchestrator.adapters as adapters
        import abr_orchestrator.tools as tools

        summary_calls = []
        jira_calls = []

        def fake_summary(robot_ip, protocol_name=None):
            summary_calls.append((robot_ip, protocol_name))
            return "ok"

        def fake_jira(robot_ip, notes=""):
            jira_calls.append((robot_ip, notes))
            return "ABC-1"

        adapters.run_summary = fake_summary
        adapters.run_jira = fake_jira

        abr_runner.init(tmp)
        tools.set_role("manager")
        _raises(lambda: tools.start_run("abr1", "no"), PermissionError)
        _raises(lambda: tools.cancel_run("missing", "no"), PermissionError)
        _raises(lambda: tools.file_ticket("missing"), PermissionError)

        tools.set_role("developer")
        a = json.loads(tools.start_run("abr1", "first"))["run_id"]
        b = json.loads(tools.start_run("abr1", "second", "{}"))["run_id"]
        assert json.loads(tools.get_run(a))["status"] == "queued"
        assert {row["script_id"] for row in json.loads(tools.list_scripts())} >= {"abr1"}
        found = json.loads(tools.query_runs("abr1", "queued", ""))
        assert {row["run_id"] for row in found["runs"]} >= {a, b}

        summary = tmp / "summary.md"
        summary.write_text("x" * 1600)
        con = sqlite3.connect(tmp / "registry.db")
        con.execute(
            "UPDATE runs SET finished_at=?, error_signature=? WHERE run_id IN (?,?)",
            ("2026-10-06T00:00:00+00:00", "sig", a, b),
        )
        con.execute("UPDATE runs SET summary_path=? WHERE run_id=?", (str(summary), a))
        con.executemany(
            "INSERT INTO run_metrics (run_id, name, value) VALUES (?,?,?)",
            [(a, "command_count", 2), (b, "command_count", 4)],
        )
        con.commit()
        con.close()

        metrics = json.loads(tools.compare_runs(f"{a},{b}"))
        assert metrics[a]["command_count"] == 2 and metrics[b]["command_count"] == 4
        trend = json.loads(tools.metric_trend("abr1", "command_count", "2020-01-01"))
        assert trend[-1]["value"] == 3
        assert {row["run_id"] for row in json.loads(tools.find_similar_failures(a))} == {a, b}
        assert {row["run_id"] for row in json.loads(tools.find_similar_failures("", "sig"))} == {a, b}
        body = json.loads(tools.read_summary(a))["summary"]
        assert body.endswith("\n\u2026 more available") and body.startswith("x" * 1500)
        assert json.loads(tools.read_summary(b)) == {"summary": None}

        assert json.loads(tools.summarize(a, "boss")) == {"summary": "ok"}
        assert summary_calls == [(_IP, None)]
        adapters.run_summary = lambda robot_ip, protocol_name=None: "  "
        assert json.loads(tools.summarize(a))["summary"] is None
        adapters.run_summary = fake_summary
        assert json.loads(tools.file_ticket(a, "look")) == {"ticket": "ABC-1"}
        assert jira_calls == [(_IP, "look")]

        _raises(lambda: tools.cancel_run(a, "no"), PermissionError)
        tools.set_role("operator")
        assert json.loads(tools.cancel_run(b, "stop"))["status"] == "cancelled"
        sid = abr_runner.add_schedule(tmp, "abr1", 60)
        assert any(row["schedule_id"] == sid for row in json.loads(tools.list_schedules()))

        tools.set_role("manager")
        _raises(lambda: tools.start_run("abr1", "again"), PermissionError)
        _raises(lambda: tools.set_role("guest"), ValueError)
        _raises(lambda: tools.tools_for("guest"), ValueError)

        manager = {tool.name for tool in tools.tools_for("manager")}
        developer = {tool.name for tool in tools.tools_for("developer")}
        operator = {tool.name for tool in tools.tools_for("operator")}
        admin = {tool.name for tool in tools.tools_for("admin")}
        assert manager == _ALL - {"start_run", "cancel_run", "file_ticket"}
        assert developer == _ALL - {"cancel_run"}
        assert operator == _ALL and admin == _ALL
        approved = {tool.name for tool in tools.tools_for("operator") if tool.needs_approval}
        assert approved == {"cancel_run", "file_ticket"}

        from agent.build_prompts import build_jira_system_prompt

        prompt = build_jira_system_prompt()
        assert "missing tip" in prompt
        assert "Always create a new issue" not in prompt
        assert "search for duplicates or update existing tickets" in prompt

        run = {"tags": json.dumps([f"ip:{_IP}"])}
        assert runner._default_hook("summary", run) == "summary"
        assert runner._default_hook("error_jira", run) == "jira"
        assert summary_calls[-1] == (_IP, None)
        assert jira_calls[-1] == (_IP, "")
        assert "agent.agent_runner" not in sys.modules
    print("ok")


if __name__ == "__main__":
    main()
