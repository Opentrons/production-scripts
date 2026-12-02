"""python tests/test_evals.py — the eval runner's reader, checks, fixture, and stubs. No model call."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from abr_orchestrator import evals


def main():
    cases = evals.parse(evals.CASES.read_text())
    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids)) and {"whats-running", "abr1-status", "runs-on-10-1"} <= set(ids)
    from abr_orchestrator.tools import tools_for

    known = {tool.name for tool in tools_for("admin")}
    for case in cases:
        assert case["role"] in {"manager", "developer", "operator", "admin"} and case["question"], case["id"]
        assert set(case["expect"] + case["any"] + case["forbid"]) <= known, case["id"]

    case = next(c for c in cases if c["id"] == "operator-file-ticket")
    assert evals.check(case, [("file_ticket", {"robot": "abr6"})], {"file_ticket"}, set(), set()) == []
    problems = evals.check(case, [("summarize", {"robot": "abr9"})], set(), {"cancel_run"}, {"cancel_run"})
    assert any("did not call file_ticket" in p for p in problems)
    assert any("robot='abr9'" in p for p in problems)
    assert any("offered cancel_run" in p for p in problems)
    assert any("not stopped for approval" in p for p in problems)

    with tempfile.TemporaryDirectory() as raw:
        state = Path(raw)
        os.environ["ABR_STATE_DIR"] = str(state)
        import abr_runner
        from abr_orchestrator import tools

        status = next(c for c in cases if c["id"] == "abr1-status")
        evals._seed(state, status["fixture"])
        evals._stub_world(status["fixture"])
        row = json.loads(asyncio.run(tools.fleet_status("abr1")))
        assert row["reachable"] and row["software"] == "10.1.0-alpha.6" and row["live_runs"][0]["protocolName"] == "Soak"

        failure = next(c for c in cases if c["id"] == "abr6-last-failure")
        evals._seed(state, failure["fixture"])
        run = abr_runner.get_run(state, "66666666-0000-4000-8000-000000000002")
        assert run["status"] == "failed" and Path(run["summary_path"]).is_file()

        outcomes = next(c for c in cases if c["id"] == "runs-on-10-1")
        evals._seed(state, outcomes["fixture"])
        counted = json.loads(tools.protocol_outcomes(software="10.1"))
        assert counted["total"] == 3 and {c["robot"] for c in counted["counts"]} == {"abr6"}

        from abr_orchestrator import agent

        assert agent.datetime.now(agent.timezone.utc) == evals.CLOCK
    print("ok")


if __name__ == "__main__":
    main()
