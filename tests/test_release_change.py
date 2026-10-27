"""Release-change agent routing and GitHub MCP configuration."""

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_model_and_prompt():
    from agent import agent_model, agent_setup
    from agent.build_prompts import build_release_change_prompt, build_release_change_system_prompt
    from abr_orchestrator.agent import STATIC

    fake_mcp = object()
    agent = agent_setup.build_release_change_agent(agent_model.release_change_model(), fake_mcp)
    assert agent.name == "Release-change agent"
    assert agent.model == "openai.gpt-6.1-sol"
    previous = agent_model.get()
    agent_model.use("us.openai.gpt-6.1-terra")
    try:
        assert agent_model.release_change_model() == "us.openai.gpt-6.1-sol"
    finally:
        agent_model.use(previous)
    assert agent.mcp_servers == [fake_mcp]
    assert agent.model_settings.reasoning.effort == "high"
    assert type(agent).__name__ == "Agent"

    prompt = build_release_change_system_prompt()
    assert '"no tip detected"' in prompt
    assert "leading regression hypotheses" in prompt
    assert "commit SHA/link, changed files" in prompt
    assert "Do not invent a tag, commit SHA, file, or diff" in prompt
    request = build_release_change_prompt("No tip detected", "10.1.0-alpha.6", "abr6")
    assert all(value in request for value in ("No tip detected", "10.1.0-alpha.6", "abr6"))

    assert "Release-change dispatch" in STATIC
    assert "Do not dismiss a direct sensor/protocol symptom" in STATIC
    assert "Skip this agent when no release is known" in STATIC
    assert "pure lab infrastructure, authentication, DNS, or" in STATIC


def test_github_mcp_config():
    from agent.github_mcp import GITHUB_MCP_URL, READ_ONLY_TOOLS, server

    old = os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN")
    os.environ["GITHUB_PERSONAL_ACCESS_TOKEN"] = "test-token"
    try:
        configured = server()
    finally:
        if old is None:
            os.environ.pop("GITHUB_PERSONAL_ACCESS_TOKEN", None)
        else:
            os.environ["GITHUB_PERSONAL_ACCESS_TOKEN"] = old
    assert configured.params["url"] == GITHUB_MCP_URL
    assert configured.params["headers"]["Authorization"] == "Bearer test-token"
    assert configured.tool_filter["allowed_tool_names"] == READ_ONLY_TOOLS
    assert all(not name.startswith(("create_", "delete_", "update_")) for name in READ_ONLY_TOOLS)
    project = json.loads((ROOT / ".cursor" / "mcp.json").read_text())
    github = project["mcpServers"]["github"]
    assert github["url"] == GITHUB_MCP_URL
    assert github["headers"]["Authorization"] == "Bearer ${env:GITHUB_PERSONAL_ACCESS_TOKEN}"
    assert "test-token" not in (ROOT / ".cursor" / "mcp.json").read_text()


def test_server_requires_token():
    from agent import github_mcp

    old_load = github_mcp._load_env
    old = os.environ.pop("GITHUB_PERSONAL_ACCESS_TOKEN", None)
    github_mcp._load_env = lambda: None
    try:
        try:
            github_mcp.server()
        except RuntimeError as exc:
            assert "GITHUB_PERSONAL_ACCESS_TOKEN" in str(exc)
        else:
            raise AssertionError("server() should refuse a missing token")
    finally:
        github_mcp._load_env = old_load
        if old is not None:
            os.environ["GITHUB_PERSONAL_ACCESS_TOKEN"] = old


async def test_tool_waits_for_analysis():
    from agents import RunContextWrapper

    from abr_orchestrator import adapters, tools
    from abr_orchestrator.context import OrchestratorContext

    seen = {}

    async def fake(error, release, context="", robot_ip="", *, trigger=None):
        seen.update(error=error, release=release, context=context, robot_ip=robot_ip, trigger=trigger)
        return "commit abcdef1 changed tip detection in pipette hardware control"

    original = adapters.run_release_change
    adapters.run_release_change = fake
    try:
        ctx = RunContextWrapper(OrchestratorContext("ada", "developer", "conv"))
        missing = json.loads(await tools.investigate_release_change(ctx, "  ", "v10.1.0"))
        raw = await tools.investigate_release_change(
            ctx, "No tip detected", "v10.1.0", "", "pickup failed on the first aspirate"
        )
    finally:
        adapters.run_release_change = original
    assert missing == {"error": "error is required"}
    body = json.loads(raw)
    assert body["release"] == "v10.1.0"
    assert body["analysis"] == "commit abcdef1 changed tip detection in pipette hardware control"
    assert seen == {
        "error": "No tip detected",
        "release": "v10.1.0",
        "context": "pickup failed on the first aspirate",
        "robot_ip": "",
        "trigger": "orchestrator:ada",
    }


async def test_adapter_uses_mocked_github_agent():
    from abr_orchestrator import adapters

    calls = []

    async def fake(error, release, context="", robot_ip="", *, trigger=None):
        calls.append((error, release, context, robot_ip, trigger))
        return "commit abc123 changed tip detection"

    original = sys.modules.get("agent.agent_runner")
    sys.modules["agent.agent_runner"] = SimpleNamespace(release_change_agent=fake)
    try:
        result = await adapters.run_release_change(
            "No tip detected",
            "10.1.0-alpha.6",
            "run r1",
            "10.0.0.1",
            trigger="test",
        )
    finally:
        if original is None:
            del sys.modules["agent.agent_runner"]
        else:
            sys.modules["agent.agent_runner"] = original
    assert result == "commit abc123 changed tip detection"
    assert calls == [("No tip detected", "10.1.0-alpha.6", "run r1", "10.0.0.1", "test")]


def main():
    test_model_and_prompt()
    test_github_mcp_config()
    test_server_requires_token()
    asyncio.run(test_tool_waits_for_analysis())
    asyncio.run(test_adapter_uses_mocked_github_agent())
    print("ok")


if __name__ == "__main__":
    main()
