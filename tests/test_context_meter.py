"""python tests/test_context_meter.py"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ABR_STATE_DIR", tempfile.mkdtemp(prefix="abr-meter-"))

from agents import Model

from abr_orchestrator.context_meter import ContextMeter, _schema as estimate_tool, _text, estimate


class Ev:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def test_text():
    item = {"type": "reasoning", "id": "rs_1", "encrypted_content": "x" * 999, "summary": [{"type": "summary_text", "text": "why"}]}
    assert _text([{"role": "user", "content": "hello"}, item]) == "hello why"
    assert estimate("") == 0 and estimate("abcd") == 1 and estimate("abcde") == 2


class _Reply(Model):
    """A model that answers every call with the same text, so a real Runner turn needs no network."""

    def __init__(self, text: str):
        self.text = text
        self.system_prompt = ""
        self.tools = []

    async def get_response(self, system_instructions, input, model_settings, tools, *args, **kwargs):
        from agents.items import ModelResponse
        from agents.usage import Usage
        from openai.types.responses import ResponseOutputMessage, ResponseOutputText

        self.system_prompt, self.tools = system_instructions, tools
        message = ResponseOutputMessage(
            id="msg_1",
            type="message",
            role="assistant",
            status="completed",
            content=[ResponseOutputText(type="output_text", text=self.text, annotations=[])],
        )
        return ModelResponse(output=[message], usage=Usage(), response_id=None)

    def stream_response(self, *args, **kwargs):
        raise NotImplementedError


async def _meter_on_real_turn():
    from agents import Runner, set_tracing_disabled
    from agents.run import RunConfig
    from agents.sandbox import SandboxRunConfig

    from abr_orchestrator.agent import orchestrator
    from abr_orchestrator.sandbox import client

    set_tracing_disabled(True)
    agent = orchestrator("u", "admin")
    model = _Reply("a" * 400)
    sandbox = await client().create(manifest=agent.default_manifest)
    await sandbox.start()
    try:
        meter = ContextMeter(sandbox, 1000)
        await Runner.run(
            agent,
            "q" * 400,
            hooks=meter,
            run_config=RunConfig(model=model, sandbox=SandboxRunConfig(session=sandbox)),
        )
    finally:
        await sandbox.aclose()
    sizes = {row["key"]: row["tokens"] for row in meter.latest["categories"]}
    assert list(sizes) == ["system", "tools", "skills", "subagents", "conversation"]
    assert "## Skills" in model.system_prompt and sizes["skills"] > 0
    assert sizes["system"] + sizes["skills"] == estimate(model.system_prompt)
    assert {tool.name for tool in model.tools} >= {"exec_command", "summarize"}
    assert sizes["tools"] + sizes["subagents"] == sum(estimate_tool(tool) for tool in model.tools)
    assert sizes["subagents"] > 0
    assert sizes["conversation"] == 200
    assert meter.latest["usedTokens"] == sum(sizes.values())
    assert meter.latest["maxTokens"] == 1000


def test_failure_is_quiet():
    meter = ContextMeter(None, 1000)
    asyncio.run(meter.on_llm_start(None, Ev(capabilities=[], tools=[]), "", []))
    asyncio.run(meter.on_llm_end(None, None, Ev(output=[])))
    assert meter.latest is None


def main():
    test_text()
    test_failure_is_quiet()
    asyncio.run(_meter_on_real_turn())
    print("ok")


if __name__ == "__main__":
    main()
