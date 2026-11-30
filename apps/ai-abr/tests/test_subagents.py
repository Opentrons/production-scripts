"""python tests/test_subagents.py

Sub-agents must use the orchestrator's model, run side by side without sharing files,
join an identical run already in flight, and report failures instead of raising.
"""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_model():
    from dataclasses import replace

    from agent import agent_model
    from abr_orchestrator.model import configure_model, load_config

    assert agent_model.get() == agent_model.DEFAULT
    os.environ["OPENAI_API_KEY"] = os.environ.get("OPENAI_API_KEY") or "test-not-a-secret"
    cfg = load_config()
    configure_model(cfg)
    assert agent_model.get() == cfg.model_id != agent_model.DEFAULT
    configure_model(replace(cfg, model_id="us.openai.other"))
    assert agent_model.get() == "us.openai.other"
    agent_model.use(agent_model.DEFAULT)


async def test_adapters():
    import types

    import abr_orchestrator.adapters as adapters

    live = peak = 0
    calls = []
    gate = asyncio.Event()

    async def fake(robot_ip, *, trigger=None):
        nonlocal live, peak
        calls.append(robot_ip)
        live += 1
        peak = max(peak, live)
        await gate.wait()
        live -= 1
        return types.SimpleNamespace(final_output=f"ticket for {robot_ip}")

    sys.modules["agent.agent_runner"] = types.SimpleNamespace(jira_agent=fake)
    try:
        # Identical calls share one run; different robots run together.
        adapters._MAX = 2
        adapters._slots.clear()
        jobs = [asyncio.ensure_future(adapters.run_jira(ip)) for ip in ("a", "a", "b", "c")]
        await asyncio.sleep(0.05)
        assert sorted(calls) == ["a", "b"], calls  # "a" once; "c" waits for a slot
        assert peak == 2
        gate.set()
        results = await asyncio.gather(*jobs)
        assert results == ["ticket for a", "ticket for a", "ticket for b", "ticket for c"]
        assert sorted(calls) == ["a", "b", "c"] and peak == 2 and not adapters._flights

        # Cancelling one waiter leaves the shared run alone; cancelling the last one stops it.
        gate.clear()
        calls.clear()
        first = asyncio.ensure_future(adapters.run_jira("d"))
        second = asyncio.ensure_future(adapters.run_jira("d"))
        await asyncio.sleep(0.05)
        first.cancel()
        await asyncio.sleep(0.05)
        assert not second.done() and live == 1
        gate.set()
        assert await second == "ticket for d" and calls == ["d"]

        gate.clear()
        only = asyncio.ensure_future(adapters.run_jira("e"))
        await asyncio.sleep(0.05)
        only.cancel()
        await asyncio.sleep(0.05)
        assert only.cancelled() and not adapters._flights
    finally:
        del sys.modules["agent.agent_runner"]
        adapters._MAX = 4
        adapters._slots.clear()


async def test_tools():
    import abr_orchestrator.adapters as adapters
    import abr_orchestrator.tools as tools
    from agents import RunContextWrapper
    from abr_orchestrator.context import OrchestratorContext

    ctx = RunContextWrapper(OrchestratorContext(user_id="u", role="developer", conversation_id="c"))
    real = adapters.run_summary, adapters.run_jira

    async def boom(robot_ip, *args, **kwargs):
        raise RuntimeError("model invocation unsupported")

    adapters.run_summary = adapters.run_jira = boom
    try:
        summary = json.loads(await tools.summarize(ctx, "abr1"))
        ticket = json.loads(await tools.file_ticket(ctx, "abr1"))
    finally:
        adapters.run_summary, adapters.run_jira = real
    assert summary["summary"] is None and "model invocation unsupported" in summary["error"]
    assert ticket["ticket"] is None and "model invocation unsupported" in ticket["error"]

    async def ok(robot_ip, *args, **kwargs):
        return "done"

    async def slow(robot_ip, *args, **kwargs):
        await asyncio.sleep(0.05)
        return "slow"

    # One failing sub-agent must not cancel the ones beside it.
    adapters.run_summary, adapters.run_jira = slow, boom
    try:
        a, b = await asyncio.gather(tools.summarize(ctx, "abr1"), tools.file_ticket(ctx, "abr6"))
    finally:
        adapters.run_summary, adapters.run_jira = real
    assert json.loads(a)["summary"] == "slow" and "error" in json.loads(b)


async def test_background():
    import abr_orchestrator.adapters as adapters
    import abr_orchestrator.jobs as jobs
    import abr_orchestrator.stream as stream
    import abr_orchestrator.tools as tools
    from agents import RunContextWrapper
    from abr_orchestrator import store
    from abr_orchestrator.context import OrchestratorContext
    from abr_runner.runner import _state

    ctx = RunContextWrapper(OrchestratorContext(user_id="u", role="developer", conversation_id="bg", background=True))
    store.ensure_conversation(_state(), "bg", None, owner="u")
    gate = asyncio.Event()
    turns = []

    async def held(robot_ip, *args, **kwargs):
        await gate.wait()
        return f"ticket for {robot_ip}"

    async def fake_turn(conv, user, text, request, title_from=None, lead_parts=()):
        jobs.turn_started(conv["id"])
        turns.append(text)
        yield ""
        jobs.turn_ended(conv["id"])

    real = adapters.run_jira, stream.stream_turn_safe
    adapters.run_jira, stream.stream_turn_safe = held, fake_turn
    try:
        # The user's turn is still streaming when the tools start the sub-agents.
        jobs.turn_started("bg")
        first = json.loads(await tools.file_ticket(ctx, "abr1"))
        again = json.loads(await tools.file_ticket(ctx, "abr1"))
        assert first["status"] == "started" and again == {**first, "status": "already running"}
        await tools.file_ticket(ctx, "abr6")
        assert [job["done"] for job in jobs.status("bg")["jobs"]] == [False, False]

        # Sub-agents done but the user's turn is still open: no report yet.
        gate.set()
        await asyncio.sleep(0.05)
        assert turns == [] and all(job["done"] for job in jobs.status("bg")["jobs"])

        jobs.turn_ended("bg")
        await asyncio.sleep(0.05)
        assert len(turns) == 1 and "ticket for 10.14.19.116" in turns[0] and "abr6" in turns[0]
        assert jobs.status("bg") == {"jobs": [], "resuming": False}
    finally:
        adapters.run_jira, stream.stream_turn_safe = real


async def test_workspaces():
    from agent import artifact_lock, workspace as ws
    from logs import artifact_cache, log

    with tempfile.TemporaryDirectory() as raw:
        base = Path(raw)
        saved = (ws.ROOT, artifact_lock.LOCK, artifact_lock.LATEST, artifact_cache._latest_run_id, log.collect)
        ws.ROOT = base / "workspaces"
        artifact_lock.LOCK = base / ".artifacts.lock"
        artifact_lock.LATEST = base / "logs" / "latest"
        artifact_cache._latest_run_id = lambda ip: f"run-{ip}"

        def collect(ip, root, need_image=False):
            (root / "logs" / "latest").mkdir(parents=True)
            (root / "logs" / "latest" / "run_log.json").write_text(ip)

        log.collect = collect
        try:
            both = asyncio.Event()
            seen = {}

            async def agent(ip):
                async with ws.workspace(ip) as root:
                    seen[ip] = root
                    if len(seen) == 2:
                        both.set()
                    await both.wait()  # both agents alive at once
                    assert (root / "logs" / "latest" / "run_log.json").read_text() == ip
                    assert (root / "logs" / "latest" / artifact_cache.MARKER).read_text() == f"run-{ip}"

            await asyncio.wait_for(asyncio.gather(agent("a"), agent("b")), 5)
            assert seen["a"] != seen["b"]
            assert not seen["a"].exists() and not seen["b"].exists()  # cleaned up
            # The lab-wide "latest" holds one complete collection, and the error agent's cache sees it.
            assert (artifact_lock.LATEST / "run_log.json").read_text() in {"a", "b"}
            assert artifact_cache._on_disk(artifact_lock.LATEST, "run-" + (artifact_lock.LATEST / "run_log.json").read_text())
            assert not artifact_cache._on_disk(artifact_lock.LATEST, "run-zzz")

            # A held lock (error agent reading) means publish is skipped, not blocked.
            (artifact_lock.LATEST / "run_log.json").write_text("keep")
            async with artifact_lock.artifacts_locked():
                async with ws.workspace("c"):
                    pass
            assert (artifact_lock.LATEST / "run_log.json").read_text() == "keep"

            # A failed collection is never published.
            def broken(ip, root, need_image=False):
                (root / "logs" / "latest").mkdir(parents=True)
                raise RuntimeError("robot unreachable")

            log.collect = broken
            try:
                async with ws.workspace("d"):
                    raise AssertionError("body must not run")
            except RuntimeError:
                pass
            assert (artifact_lock.LATEST / "run_log.json").read_text() == "keep"
            assert not list(ws.ROOT.iterdir())
        finally:
            ws.ROOT, artifact_lock.LOCK, artifact_lock.LATEST, artifact_cache._latest_run_id, log.collect = saved


def test_seen_again_comment():
    from ticketing.jira import _format_matches, _seen_again_text, _summary_jql

    desc = "## Run\n- Robot: abr6\n"
    assert _seen_again_text("abr6", desc) == "Seen again on robot abr6."
    assert _seen_again_text("ABR6", desc) == "Seen again on robot ABR6."
    assert _seen_again_text("abr9", desc) == (
        "Seen again on robot abr9. Also seen on another robot (abr6)."
    )
    assert _seen_again_text("abr9", "") == "Seen again on robot abr9."
    jql = _summary_jql('stallOrCollision "abr6"')
    assert 'summary ~ "stallOrCollision abr6"' in jql and "RQA-6052" in jql
    assert _summary_jql("   ") == ""
    assert _format_matches({"issues": []}) == "none"
    line = _format_matches(
        {"issues": [{"key": "RQA-9", "fields": {"summary": " [ABR] stall ", "status": {"name": "Done"}}}]}
    )
    assert line == "RQA-9 | Done | [ABR] stall"


def test_jira_similar_tools():
    from agents.tool_context import ToolContext

    import ticketing.jira as jira

    os.environ["JIRA_EMAIL"] = "a@b.c"
    os.environ["JIRA_API_TOKEN"] = "tok"
    calls = []

    class Resp:
        def __init__(self, ok, payload=None, status=200, text=""):
            self.ok, self.status_code, self.text = ok, status, text
            self._payload = payload or {}

        def json(self):
            return self._payload

    def post(url, **kwargs):
        calls.append((url, kwargs.get("json")))
        if url.endswith("/search/jql"):
            return Resp(True, {"issues": [{
                "key": "RQA-42",
                "fields": {"summary": "[ABR] stallOrCollision", "status": {"name": "Open"}},
            }]})
        if url.endswith("/comment"):
            return Resp(True, {})
        return Resp(False, status=500, text="nope")

    def get(url, **kwargs):
        calls.append((url, kwargs.get("params")))
        return Resp(True, {"fields": {"description": "- Robot: abr6\n"}})

    def call(tool, args):
        raw = json.dumps(args)
        ctx = ToolContext(context=None, tool_name=tool.name, tool_call_id="t", tool_arguments=raw)
        return asyncio.run(tool.on_invoke_tool(ctx, raw))

    real = jira.requests.post, jira.requests.get
    jira.requests.post, jira.requests.get = post, get
    try:
        assert call(jira.search_similar_issues, {"error": "  "}) == "need an error kind or code"
        assert call(jira.search_similar_issues, {"error": "stallOrCollision"}) == (
            "RQA-42 | Open | [ABR] stallOrCollision"
        )
        assert calls[-1][0].endswith("/rest/api/3/search/jql")
        assert 'summary ~ "stallOrCollision"' in calls[-1][1]["jql"]
        assert call(jira.comment_seen_again, {"issue_key": "nope", "robot": "abr9"}).startswith("refused")
        assert call(jira.comment_seen_again, {"issue_key": "RQA-42", "robot": " "}) == "need a robot name"
        assert call(jira.comment_seen_again, {"issue_key": "RQA-42", "robot": "abr9"}) == (
            "RQA-42 https://opentrons.atlassian.net/browse/RQA-42"
        )
        assert calls[-1][1]["body"] == "Seen again on robot abr9. Also seen on another robot (abr6)."

        def post_fail(url, **kwargs):
            return Resp(False, status=400, text="bad jql")

        jira.requests.post = post_fail
        assert call(jira.search_similar_issues, {"error": "stall"}).startswith("400 ")
    finally:
        jira.requests.post, jira.requests.get = real


def test_jira_attach_root():
    from ticketing.jira import attach_jira_file_in

    a, b = attach_jira_file_in(Path("/one")), attach_jira_file_in(Path("/two"))
    assert a is not b and a.name == b.name == "attach_jira_file"


def test_jira_attach_stays_in_root():
    from agents.tool_context import ToolContext

    from ticketing.jira import attach_jira_file_in

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw) / "ws"
        root.mkdir()
        (Path(raw) / ".env").write_text("JIRA_API_TOKEN=x")
        tool = attach_jira_file_in(root)

        def call(path):
            args = json.dumps({"issue_key": "RQA-1", "path": path})
            ctx = ToolContext(context=None, tool_name=tool.name, tool_call_id="t", tool_arguments=args)
            return asyncio.run(tool.on_invoke_tool(ctx, args))

        for path in ("../.env", str(Path(raw) / ".env"), "/etc/hosts"):
            assert call(path).startswith("refused"), path
        assert call("missing.zip").startswith("not found")


def main():
    with tempfile.TemporaryDirectory() as raw:
        os.environ["ABR_STATE_DIR"] = raw
        test_model()
        asyncio.run(test_adapters())
        asyncio.run(test_tools())
        asyncio.run(test_background())
        asyncio.run(test_workspaces())
        test_seen_again_comment()
        test_jira_similar_tools()
        test_jira_attach_root()
        test_jira_attach_stays_in_root()
    print("ok")


if __name__ == "__main__":
    main()
