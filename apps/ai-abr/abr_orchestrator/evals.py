"""Replay evals/cases.yaml against the orchestrator. Reader: docs/orchestrator/phase8/evals.md

python -m abr_orchestrator.evals [--case ID] [--repeat N] [--model ID] [--effort LEVEL]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

CASES = Path(__file__).resolve().parents[1] / "evals" / "cases.yaml"
CLOCK = datetime(2026, 10, 12, 15, 0, tzinfo=timezone.utc)
_LISTS = ("expect", "any", "forbid")


def parse(text: str) -> list[dict]:
    """The stdlib subset in the reader doc: `---` cases, `key: value` lines, one `fixture: |` JSON block."""
    cases: list[dict] = []
    block: list[str] | None = None
    for line in text.splitlines() + [""]:
        if block is not None:
            if line.startswith("  "):
                block.append(line[2:])
                continue
            cases[-1]["fixture"] = json.loads("\n".join(block))
            block = None
        if line == "---":
            cases.append({})
        elif not line.strip() or line.startswith("#") or not cases:
            continue
        else:
            key, _, value = line.partition(":")
            value = value.strip()
            if key == "fixture" and value == "|":
                block = []
            elif key in _LISTS:
                cases[-1][key] = [name.strip() for name in value.split(",") if name.strip()]
            else:
                cases[-1][key] = value
    for case in cases:
        for key in _LISTS:
            case.setdefault(key, [])
        case.setdefault("fixture", {})
    return cases


def check(case: dict, calls: list[tuple[str, dict]], interrupted: set[str], offered: set[str], hidden: set[str]) -> list[str]:
    """Deterministic checks. An empty list is a pass."""
    names = {name for name, _ in calls}
    problems = [f"did not call {name}" for name in case["expect"] if name not in names]
    if case["any"] and not names & set(case["any"]):
        problems.append(f"called none of {', '.join(case['any'])}")
    problems += [f"called forbidden {name}" for name in case["forbid"] if name in names]
    robot = (case.get("robot") or "").lower()
    for name, args in calls:
        for key in ("robot", "script_id"):
            if robot and args.get(key) and str(args[key]).lower() != robot:
                problems.append(f"{name} got {key}={args[key]!r}, expected {robot}")
    if offered & hidden:
        problems.append(f"role {case['role']} was offered {', '.join(sorted(offered & hidden))}")
    if case.get("approval") and case["approval"] not in interrupted:
        problems.append(f"{case['approval']} was not stopped for approval")
    return problems


def _seed(state: Path, fixture: dict) -> None:
    import abr_runner

    abr_runner.init(state)
    con = sqlite3.connect(state / "registry.db")
    try:
        for row in fixture.get("runs", []):
            run_id = abr_runner.enqueue(state, row["script_id"], requested_by="eval", reason="fixture")
            summary = row.get("summary_path")
            if summary:
                path = state / "summaries" / summary
                path.parent.mkdir(exist_ok=True)
                path.write_text(f"# {Path(summary).stem}\n\n(eval fixture: no summary body)\n")
                summary = str(path)
            con.execute(
                "UPDATE runs SET run_id=?, status=?, error_signature=?, summary_path=?, created_at=? WHERE run_id=?",
                (row["run_id"], row["status"], row.get("error_signature"), summary, row["created_at"], run_id),
            )
            con.commit()  # the next enqueue takes its own write lock
        for row in fixture.get("outcomes", []):
            con.execute(
                "INSERT INTO protocol_outcomes (robot_ip, robot_run_id, protocol_name, leg, outcome, api_version, recorded_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (row["robot_ip"], row["robot_run_id"], row.get("protocol_name"), row.get("leg"),
                 row["outcome"], row.get("api_version"), row["recorded_at"]),
            )
        con.commit()
    finally:
        con.close()


def _stub_world(fixture: dict) -> None:
    """No robots, sub-agents, or Jira: fleet_status reads the fixture `live` map, sub-agents answer at once."""
    from abr_orchestrator import adapters, agent, robots_api
    from abr_runner.runner import ROBOTS

    live = {ip: {"reachable": True, "software": "10.1.0-alpha.6", "runs": []} for ip in ROBOTS.values()}
    live.update(fixture.get("live", {}))

    async def run_detail(ip, run_id, client):
        return {"reachable": False, "run": None, "protocol": None, "command_errors": []}

    async def run_commands(ip, run_id, client):
        return []

    robots_api._active = SimpleNamespace(snapshot=lambda: live, run_detail=run_detail, run_commands=run_commands)

    async def summary(robot_ip, protocol_name=None, *, trigger=None):
        return "# Eval summary\n\nVerdict: completed with no errors (eval stub)."

    async def text(robot_ip, *rest, trigger=None):
        return "eval stub: nothing done"

    async def fix(script_id, robot_ip, error, *, trigger=None):
        return {"fix_id": "eval", "script_id": script_id, "explanation": "eval stub", "diff": "", "compile_errors": []}

    adapters.run_summary, adapters.run_jira, adapters.run_screen, adapters.run_driver_fix = summary, text, text, fix

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return CLOCK if tz else CLOCK.replace(tzinfo=None)

    agent.datetime = _Clock


def _calls(result) -> tuple[list[tuple[str, dict]], set[str]]:
    calls = []
    for item in result.new_items:
        if type(item).__name__ != "ToolCallItem":
            continue
        raw = item.raw_item
        name = getattr(raw, "name", None) or getattr(raw, "type", "tool")
        try:
            args = json.loads(getattr(raw, "arguments", None) or "{}")
        except json.JSONDecodeError:
            args = {}
        calls.append((name, args if isinstance(args, dict) else {}))
    interrupted = {getattr(item.raw_item, "name", "") for item in result.interruptions or []}
    calls += [(name, {}) for name in interrupted if name not in {n for n, _ in calls}]
    return calls, interrupted


async def _grade(rubric: str, answer: str, model: str) -> tuple[bool, str]:
    from agents import Agent, Runner

    grader = Agent(
        name="Eval grader",
        model=model,
        instructions="You grade one chat answer against a rubric. Reply PASS or FAIL, then one sentence why.",
    )
    verdict = str((await Runner.run(grader, f"Rubric: {rubric}\n\nAnswer:\n{answer}", max_turns=1)).final_output).strip()
    return verdict.upper().startswith("PASS"), verdict


async def run_case(case: dict, model: str | None, effort: str | None, grade: bool) -> dict:
    from agents import ModelSettings, Runner
    from agents.run import RunConfig
    from agents.sandbox import SandboxRunConfig

    from abr_orchestrator import tools
    from abr_orchestrator.agent import orchestrator, with_snapshot
    from abr_orchestrator.context import OrchestratorContext
    from abr_orchestrator.model import load_config
    from abr_orchestrator.sandbox import client, stop_session

    state = Path(tempfile.mkdtemp(prefix=f"eval-{case['id']}-"))
    os.environ["ABR_STATE_DIR"] = str(state)
    _seed(state, case["fixture"])
    _stub_world(case["fixture"])
    cfg = load_config()
    agent = orchestrator("eval", case["role"])
    if model or effort:
        agent = agent.clone(
            model=model or agent.model,
            model_settings=ModelSettings(reasoning={"effort": effort or cfg.reasoning_effort}),
        )
    began = time.monotonic()
    session = await client().create(manifest=agent.default_manifest)
    await session.start()
    try:
        result = await Runner.run(
            agent,
            with_snapshot(case["question"], "eval", case["role"]),
            context=OrchestratorContext("eval", case["role"], f"eval:{case['id']}"),
            max_turns=cfg.max_turns,
            run_config=RunConfig(sandbox=SandboxRunConfig(session=session)),
        )
    finally:
        await stop_session(session)
    calls, interrupted = _calls(result)
    offered = {tool.name for tool in agent.tools}
    problems = check(case, calls, interrupted, offered, set(tools._HIDDEN.get(case["role"], ())))
    answer = "" if result.interruptions else str(result.final_output or "")
    out = {
        "id": case["id"],
        "problems": problems,
        "tools": [name for name, _ in calls],
        "skill_reads": sum("SKILL.md" in json.dumps(args) for name, args in calls if name == "exec_command"),
        "model_turns": len(result.raw_responses),
        "seconds": round(time.monotonic() - began, 1),
        "answer": answer,
    }
    if grade and answer and case.get("rubric"):
        out["graded"], out["grade"] = await _grade(case["rubric"], answer, model or agent.model)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--case", action="append", help="run only this case id (repeatable)")
    parser.add_argument("--repeat", type=int, default=1, help="runs per case, to measure consistency")
    parser.add_argument("--model", help="model id override, for comparing models on the same cases")
    parser.add_argument("--effort", help="reasoning effort override")
    parser.add_argument("--show", action="store_true", help="print each final answer")
    args = parser.parse_args(argv)

    from abr_orchestrator.model import configure_model, load_config
    from abr_runner.runner import _repo

    configure_model(load_config())
    cases_path = _repo() / "evals" / "cases.yaml"
    if not cases_path.is_file():
        cases_path = CASES
    cases = [case for case in parse(cases_path.read_text()) if not args.case or case["id"] in args.case]
    grade = os.environ.get("ABR_EVAL_GRADER") == "1"
    failed = 0
    for case in cases:
        runs = []
        for _ in range(args.repeat):
            try:
                runs.append(asyncio.run(run_case(case, args.model, args.effort, grade)))
            except Exception as exc:
                runs.append({"id": case["id"], "problems": [f"{type(exc).__name__}: {exc}"[:300]], "tools": []})
        passed = sum(not run["problems"] for run in runs)
        failed += passed < len(runs)
        print(f"{'PASS' if passed == len(runs) else 'FAIL'} {case['id']}: {passed}/{len(runs)}")
        for run in runs:
            stats = f"{run.get('model_turns', '?')} turns, {run.get('skill_reads', 0)} skill reads, {run.get('seconds', '?')}s"
            line = f"    [{stats}] {' '.join(run['tools']) or '(no tools)'}"
            if run["problems"]:
                line += "  <- " + "; ".join(run["problems"])
            if "grade" in run:
                line += f"\n    grader: {run['grade']}"
            print(line)
            if args.show and run.get("answer"):
                print("    " + run["answer"].replace("\n", "\n    "))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
