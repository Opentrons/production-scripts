"""python tests/test_tools.py"""

import asyncio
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
    "robot_protocols",
    "build_custom_driver",
    "start_run",
    "cancel_run",
    "get_run",
    "query_runs",
    "protocol_outcomes",
    "find_similar_failures",
    "read_summary",
    "summarize",
    "create_artifact",
    "file_ticket",
    "investigate_release_change",
    "list_schedules",
    "fleet_status",
    "get_robot_run",
    "get_robot_protocol",
    "driver_state",
    "fix_driver",
    "apply_driver_fix",
    "fix_screen",
    "robot_notes",
    "save_robot_note",
    "ask_question",
}
_IP = "10.14.19.116"
_USER = "ada"


def _raises(fn, exc):
    try:
        fn()
    except exc:
        return
    raise AssertionError(exc.__name__)


def _ctx(role, user=_USER):
    from agents import RunContextWrapper

    from abr_orchestrator.context import OrchestratorContext

    return RunContextWrapper(OrchestratorContext(user_id=user, role=role, conversation_id="conv"))


def _call(fn, *args, **kwargs):
    return asyncio.run(fn(*args, **kwargs))


def _robot_protocol(tmp, tools, store, manager):
    from types import SimpleNamespace

    from abr_orchestrator import robots_api

    async def live(ip, client):
        return {"reachable": True, "run": {"id": "r-live", "robotStatus": "running"}}

    async def protocol_file(ip, run_id, client):
        assert (ip, run_id) == ("10.14.19.69", "r-live")
        return {"protocol_id": "p", "protocol_name": "Illumina RNA", "file": "12_Illumina.py", "source": b"metadata = {}\n"}

    saved = robots_api._active
    robots_api._active = SimpleNamespace(live=live, protocol_file=protocol_file)
    try:
        out = json.loads(_call(tools.get_robot_protocol, manager, "abr12"))
    finally:
        robots_api._active = saved
    assert out["robot"] == "abr12" and out["run_id"] == "r-live" and out["source"] == "metadata = {}\n"
    assert out["artifact"]["filename"] == "12_Illumina.py" and out["artifact"]["title"] == "abr12 · Illumina RNA"
    doc = store.get_artifact(tmp, out["artifact"]["id"], owner=_USER)
    assert doc["content"] == "metadata = {}\n" and doc["filename"] == "12_Illumina.py"


def _ask_question(tools):
    questions = [
        tools.Question(id="robot", prompt="Which robot?", options=[
            tools.QuestionOption(id="abr6", label="abr6"), tools.QuestionOption(id="abr10", label="abr10")]),
        tools.Question(id="logs", prompt="Which logs?", allow_multiple=True, options=[
            tools.QuestionOption(id="api", label="api.log"), tools.QuestionOption(id="serial", label="serial.log")]),
    ]
    ctx = _ctx("manager")
    assert json.loads(_call(tools.ask_question, ctx, questions)) == {"outcome": "skipped"}, "no reply is a skip"
    ctx.context.answers = {"outcome": "answered", "answers": [
        {"question_id": "robot", "selected_option_ids": ["abr6", "abr10", "nope"]},
        {"question_id": "logs", "selected_option_ids": ["api", "serial"], "other": "  weston.log "},
        {"question_id": "unknown", "selected_option_ids": ["x"]},
    ]}
    assert json.loads(_call(tools.ask_question, ctx, questions)) == {"outcome": "answered", "answers": [
        {"question_id": "robot", "selected_option_ids": ["abr6"]},
        {"question_id": "logs", "selected_option_ids": ["api", "serial"], "other": "weston.log"},
    ]}
    assert ctx.context.answers is None, "a reply answers one call only"
    ctx.context.answers = {"outcome": "skipped"}
    assert json.loads(_call(tools.ask_question, ctx, questions)) == {"outcome": "skipped"}


def _driver_repair(tmp, tools, adapters, developer, operator, manager):
    from abr_orchestrator import driver_fixes
    from utils import checkpoint

    assert json.loads(tools.driver_state("abr1"))["checkpoint"] is None
    checkpoint.save(_IP, leg="forward", protocol="P", phase="reset", traceback="Traceback ... LookupError: x")
    state = json.loads(tools.driver_state("abr1"))
    assert state["checkpoint"]["phase"] == "reset" and "traceback" not in state["checkpoint"]
    assert state["resume_would"] == "return to the dashboard, then launch the reverse protocol"
    _raises(lambda: tools.driver_state("Ultima"), ValueError)

    repo = tmp / "repo"
    (repo / "protocol_runs").mkdir(parents=True)
    (repo / "utils").mkdir()
    driver = repo / "protocol_runs" / "abr1.py"
    driver.write_text('DATE = "9/21/26"\n')
    os.environ["ABR_REPO"] = str(repo)
    calls = []

    async def fake_fix(script_id, ip, error, *, trigger=None):
        calls.append((script_id, ip, error))
        before = driver_fixes._code(repo)
        after = {**before, "protocol_runs/abr1.py": 'DATE = "10/13/26"\n'}
        fix_id = "abcdef123456"
        (driver_fixes._dir()).mkdir(parents=True, exist_ok=True)
        (driver_fixes._dir() / f"{fix_id}.json").write_text(json.dumps({
            "script_id": script_id, "applied_at": None,
            "files": {"protocol_runs/abr1.py": {"before": before["protocol_runs/abr1.py"], "after": after["protocol_runs/abr1.py"]}},
        }))
        return {"fix_id": fix_id, "script_id": script_id, "explanation": "Date Added moved.",
                "diff": driver_fixes._diff(before, after), "compile_errors": []}

    adapters.run_driver_fix = fake_fix
    try:
        _raises(lambda: _call(tools.fix_driver, manager, "abr1", "boom"), PermissionError)
        fix = json.loads(_call(tools.fix_driver, developer, "abr1", "LookupError: no row"))
        assert calls[-1] == ("abr1", _IP, "LookupError: no row")
        assert fix["fix_id"] == "abcdef123456" and '+DATE = "10/13/26"' in fix["diff"] and fix["artifact"]
        _call(tools.fix_driver, developer, "abr1")
        assert "LookupError: x" in calls[-1][2], "falls back to the checkpoint traceback"

        driver.write_text('DATE = "1/1/26"\n')
        assert "changed since" in json.loads(_call(tools.apply_driver_fix, developer, "abcdef123456"))["error"]
        driver.write_text('DATE = "9/21/26"\n')
        done = json.loads(_call(tools.apply_driver_fix, developer, "abcdef123456"))
        assert done["files"] == ["protocol_runs/abr1.py"] and driver.read_text() == 'DATE = "10/13/26"\n'
        assert done["takes_effect"] == "the next time the driver starts"
        assert "already applied" in json.loads(_call(tools.apply_driver_fix, developer, "abcdef123456"))["error"]
        assert "unknown fix" in json.loads(_call(tools.apply_driver_fix, developer, "../../etc"))["error"]
        assert not driver_fixes._broken({"a.py": "x = 1\n"}) and driver_fixes._broken({"a.py": "x = (\n"})

        _raises(lambda: _call(tools.fix_screen, developer, "abr1", "close the modal"), PermissionError)
        run_id = abr_runner.enqueue(tmp, "abr1")
        abr_runner.claim(tmp)
        assert "stop it first" in json.loads(_call(tools.fix_screen, operator, "abr1", "close the modal"))["error"]
        abr_runner.request_cancel(tmp, run_id)
    finally:
        del os.environ["ABR_REPO"]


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

        async def fake_summary(robot_ip, protocol_name=None, *, trigger=None):
            summary_calls.append((robot_ip, protocol_name, trigger))
            return "ok"

        async def fake_jira(robot_ip, notes="", *, trigger=None):
            jira_calls.append((robot_ip, notes, trigger))
            return "ABC-1"

        real_summary = adapters.run_summary
        adapters.run_summary = fake_summary
        adapters.run_jira = fake_jira

        abr_runner.init(tmp)
        manager = _ctx("manager")
        _raises(lambda: _call(tools.start_run, manager, "abr1", "no"), PermissionError)
        _raises(lambda: _call(tools.cancel_run, manager, "missing", "no"), PermissionError)
        _raises(lambda: _call(tools.file_ticket, manager, "missing"), PermissionError)

        developer = _ctx("developer")
        a = json.loads(_call(tools.start_run, developer, "abr1", "first"))["run_id"]
        b = json.loads(_call(tools.start_run, developer, "abr1", "second", "{}"))["run_id"]
        assert _USER in json.loads(tools.get_run(a))["requested_by"]
        assert json.loads(tools.get_run(a))["requested_by"] == f"{_USER} (developer)"
        assert json.loads(tools.get_run(a))["status"] == "queued"
        scripts = json.loads(tools.list_scripts())
        assert {row["script_id"] for row in scripts} >= {"abr1"}
        abr1 = next(row for row in scripts if row["script_id"] == "abr1")
        assert set(abr1) == {"script_id", "ip", "enabled", "params"} and abr1["ip"]
        assert abr1["params"]["mode"]["default"] == "24/7"
        assert not set(tools._RUNNER_ONLY) & set(json.loads(tools.get_run(a)))
        found = json.loads(tools.query_runs("abr1", "queued", ""))
        assert {row["run_id"] for row in found["runs"]} >= {a, b} and found["next_cursor"] is None
        first = json.loads(tools.query_runs("abr1", limit=1))
        assert len(first["runs"]) == 1 and first["next_cursor"]
        assert first["total"] == 2 and first["counts"] == {"status": {"queued": 2}, "script_id": {"abr1": 2}}, "counts cover every page"
        rest = json.loads(tools.query_runs("abr1", cursor=first["next_cursor"]))
        assert {row["run_id"] for row in first["runs"] + rest["runs"]} == {a, b}
        assert tools._clip(list(range(22)))[-1] == "\u2026 2 more not shown; narrow the filters"

        summary = tmp / "summary.md"
        summary.write_text("x" * 1600)
        con = sqlite3.connect(tmp / "registry.db")
        con.execute(
            "UPDATE runs SET finished_at=?, error_signature=? WHERE run_id IN (?,?)",
            ("2026-10-06T00:00:00+00:00", "sig", a, b),
        )
        con.execute("UPDATE runs SET summary_path=? WHERE run_id=?", (str(summary), a))
        con.commit()
        con.close()

        assert {row["run_id"] for row in json.loads(tools.find_similar_failures(a))} == {a, b}
        assert {row["run_id"] for row in json.loads(tools.find_similar_failures("", "sig"))} == {a, b}

        con = sqlite3.connect(tmp / "registry.db")
        con.executemany(
            "INSERT INTO protocol_outcomes (robot_ip, robot_run_id, protocol_name, leg, outcome, api_version, recorded_at)"
            " VALUES (?,?,?,?,?,?,?)",
            [(_IP, f"r{i}", "P", "forward", "completed" if i % 5 else "error", "10.1.0-alpha.6", f"2026-10-06T00:{i:02d}:00Z")
             for i in range(25)] + [("10.9.9.9", "x", "Q", "reverse", "completed", None, "2026-10-06T01:00:00Z")],
        )
        con.commit()
        con.close()
        outcomes = json.loads(tools.protocol_outcomes(software="10.1"))
        assert outcomes["total"] == 25 and len(outcomes["outcomes"]) == 20
        by = {(c["robot"], c["outcome"]): c["runs"] for c in outcomes["counts"]}
        assert by == {("abr1", "completed"): 20, ("abr1", "error"): 5}
        assert all(row["robot"] == "abr1" for row in outcomes["outcomes"])
        assert {v["robot"] for v in outcomes["versions"]} == {"abr1", "unknown robot at 10.9.9.9"}

        made = json.loads(_call(tools.summarize, developer, "ABR1"))
        artifact = made.pop("artifact")
        assert made == {"robot": "ABR1", "ip": _IP, "summary": "ok"}
        from abr_orchestrator import store

        store.ensure_conversation(tmp, "conv", None, owner=_USER)
        saved = store.get_artifact(tmp, artifact["id"], owner=_USER)
        _raises(lambda: store.get_artifact(tmp, artifact["id"], owner="someone-else"), store.StoreError)
        assert saved["content"] == "ok" and saved["title"] == "ABR1 protocol run summary"
        assert saved["conversation_id"] == "conv" and saved["created_by"] == f"{_USER} (developer)"
        attached = json.loads(_call(tools.read_summary, manager, a))
        assert store.get_artifact(tmp, attached["artifact"]["id"], owner=_USER)["content"] == "x" * 1600
        assert attached["artifact"]["title"] == "summary" and attached["summary"] == "x" * 1600
        summary.write_text("y" * 8100)
        long = json.loads(_call(tools.read_summary, manager, a))["summary"]
        assert long.startswith("y" * 8000) and long.endswith("\n\u2026 more available")
        assert "no summary file" in json.loads(_call(tools.read_summary, manager, b))["error"]
        assert "error" in json.loads(_call(tools.read_summary, manager, "", "../etc/passwd"))
        assert "pass run_id or file_name" in json.loads(_call(tools.read_summary, manager))["error"]
        real_save = store.save_artifact

        def broken(*args, **kwargs):
            raise RuntimeError("disk full")

        store.save_artifact = broken
        failed = json.loads(_call(tools.summarize, developer, "abr1"))
        assert "artifact" not in failed and failed["summary"] == "ok" and "could not be attached" in failed["artifact_error"]
        assert "error" in json.loads(_call(tools.create_artifact, manager, "Weekly", "# Week"))
        store.save_artifact = real_save
        del summary_calls[-1]  # the extra call made above
        made_doc = json.loads(_call(tools.create_artifact, manager, "Weekly", "# Week"))
        assert store.get_artifact(tmp, made_doc["artifact"]["id"], owner=_USER)["content"] == "# Week"
        _robot_protocol(tmp, tools, store, manager)
        assert summary_calls == [(_IP, None, f"orchestrator:{_USER}")]
        assert json.loads(_call(tools.summarize, manager, "abr6"))["ip"] == "10.14.19.114"
        assert json.loads(_call(tools.summarize, manager, "Ultima"))["ip"] == "10.14.19.159"
        assert json.loads(_call(tools.summarize, manager, "10.14.19.113"))["ip"] == "10.14.19.113"
        _raises(lambda: _call(tools.summarize, developer, "abr99"), ValueError)

        async def blank(robot_ip, protocol_name=None, *, trigger=None):
            return "  "

        adapters.run_summary = blank
        assert json.loads(_call(tools.summarize, developer, "abr1"))["summary"] is None
        adapters.run_summary = fake_summary
        assert json.loads(_call(tools.file_ticket, developer, "abr1", "look")) == {
            "robot": "abr1", "ip": _IP, "ticket": "ABC-1"
        }
        assert jira_calls == [(_IP, "look", f"orchestrator:{_USER}")]

        _raises(lambda: _call(tools.cancel_run, developer, a, "no"), PermissionError)
        operator = _ctx("operator")
        assert json.loads(_call(tools.cancel_run, operator, b, "stop"))["status"] == "cancelled"
        assert _USER in json.loads(tools.get_run(b))["requested_by"]
        sid = abr_runner.add_schedule(tmp, "abr1", 60)
        assert any(row["schedule_id"] == sid for row in json.loads(tools.list_schedules()))

        import types

        from abr_orchestrator import robots_api

        robot, robot_ip = next(iter(runner.ROBOTS.items()))
        done = {"id": "r0", "status": "succeeded"}
        busy = {"id": "r1", "status": "running", "protocolName": "Soak"}
        cached = {robot_ip: {"reachable": True, "software": "10.1.0-alpha.6", "runs": [robots_api.well(done), robots_api.well(busy)]}}
        robots_api._active = types.SimpleNamespace(snapshot=lambda: cached)
        try:
            rows = {row["robot"]: row for row in json.loads(_call(tools.fleet_status))}
            one = json.loads(_call(tools.fleet_status, robot))
            _raises(lambda: _call(tools.fleet_status, "abr99"), ValueError)
        finally:
            robots_api._active = None
        assert not abr_runner.query_runs(tmp, status="running")["runs"]
        assert rows[robot]["reachable"] is True
        assert rows[robot]["software"] == "10.1.0-alpha.6"
        assert [run["id"] for run in rows[robot]["live_runs"]] == ["r1"]
        assert rows[robot]["latest_run"]["protocolName"] == "Soak"
        assert "protocol_runs" not in rows[robot]
        assert one["robot"] == robot and [run["id"] for run in one["live_runs"]] == ["r1"]

        _raises(lambda: _call(tools.start_run, manager, "abr1", "again"), PermissionError)
        assert not hasattr(tools, "set_role")
        _raises(lambda: tools.tools_for("guest"), ValueError)

        manager_tools = {tool.name for tool in tools.tools_for("manager")}
        developer_tools = {tool.name for tool in tools.tools_for("developer")}
        operator_tools = {tool.name for tool in tools.tools_for("operator")}
        admin = {tool.name for tool in tools.tools_for("admin")}
        assert manager_tools == _ALL - {"start_run", "cancel_run", "file_ticket", "fix_driver", "apply_driver_fix", "fix_screen", "build_custom_driver"}
        assert developer_tools == _ALL - {"cancel_run", "fix_screen"}
        assert operator_tools == _ALL and admin == _ALL
        approved = {tool.name for tool in tools.tools_for("operator") if tool.needs_approval}
        assert approved == {"cancel_run", "file_ticket", "apply_driver_fix", "fix_screen", "build_custom_driver", "save_robot_note", "ask_question"}
        assert store.required_roles_for("save_robot_note") == list(tools._ROLES)
        assert store.required_roles_for("build_custom_driver") == ["developer", "operator", "admin"]
        assert store.required_roles_for("ask_question") == list(tools._ROLES)
        _ask_question(tools)

        from agents import RunContextWrapper

        from abr_orchestrator.context import OrchestratorContext

        lee = RunContextWrapper(OrchestratorContext("lee", "manager", "conv", name="Lee"))
        saved = json.loads(_call(tools.save_robot_note, lee, "ABR6", " Jaw sticks after ~200 cycles "))
        assert (saved["robot"], saved["text"], saved["created_by"], saved["source"]) == ("abr6", "Jaw sticks after ~200 cycles", "Lee", "agent")
        assert [n["id"] for n in json.loads(tools.robot_notes(lee, "abr6"))] == [saved["id"]]
        assert json.loads(tools.robot_notes(_ctx("operator", "maria"), "abr6")) == [], "notes are per user"
        _raises(lambda: tools.robot_notes(lee, "abr99"), ValueError)
        _raises(lambda: _call(tools.save_robot_note, lee, "abr6", " "), store.StoreError)

        _driver_repair(tmp, tools, adapters, developer, operator, manager)
        start = next(tool for tool in tools.tools_for("operator") if tool.name == "start_run")
        assert "ctx" not in start.params_json_schema.get("properties", {})

        from agent.build_prompts import build_jira_system_prompt

        prompt = build_jira_system_prompt()
        assert "missing tip" in prompt
        assert "search_similar_issues" in prompt
        assert "comment_seen_again" in prompt
        assert "search for duplicates or update existing tickets" not in prompt

        run = {"tags": json.dumps([f"ip:{_IP}"])}
        assert runner._default_hook("summary", run) == "summary"
        assert runner._default_hook("error_jira", run) == "jira"
        assert summary_calls[-1] == (_IP, None, "post_run_hook")
        assert jira_calls[-1] == (_IP, "", "post_run_hook")
        assert "agent.agent_runner" not in sys.modules

        import types

        written = tmp / "abr6 summary.md"
        written.write_text("# ABR6 run\nVerdict: pass\n")

        async def fake_agent(robot_ip, protocol_name=None, *, trigger=None):
            return types.SimpleNamespace(final_output="done", summary_path=written)

        sys.modules["agent.agent_runner"] = types.SimpleNamespace(summary_agent=fake_agent)
        try:
            text = asyncio.run(real_summary("10.14.19.114"))
            assert text.startswith("# ABR6 run\nVerdict: pass") and str(written) in text
            written.write_text("")
            assert asyncio.run(real_summary("10.14.19.114")) == "done"
        finally:
            del sys.modules["agent.agent_runner"]
    print("ok")


if __name__ == "__main__":
    main()
