"""Rough size of each part of a chat model request, for the composer's context ring."""

from __future__ import annotations

import json
import logging

from agents import RunHooks
from agents.sandbox.capabilities import Skills
from agents.sandbox.runtime_agent_preparation import clone_capabilities

logger = logging.getLogger(__name__)

# Same names as SUB_AGENTS in web/src/lib/tool-labels.ts.
SUB_AGENTS = {"summarize", "file_ticket", "investigate_release_change", "fix_driver", "fix_screen", "build_custom_driver"}
# Ids, enum values and encrypted reasoning are not read by the model as text.
_SKIP = {"id", "call_id", "type", "status", "role", "encrypted_content"}


def estimate(text: str) -> int:
    """About four characters per token. tiktoken would download its vocabulary on first use."""
    return (len(text) + 3) // 4


def _text(value) -> str:
    if hasattr(value, "model_dump"):
        value = value.model_dump(exclude_none=True)
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        value = [item for key, item in value.items() if key not in _SKIP]
    if isinstance(value, (list, tuple)):
        return " ".join(filter(None, map(_text, value)))
    return ""


def _schema(tool) -> int:
    return estimate(
        json.dumps(
            {
                "name": getattr(tool, "name", ""),
                "description": getattr(tool, "description", "") or "",
                "parameters": getattr(tool, "params_json_schema", None),
            }
        )
    )


class ContextMeter(RunHooks):
    """Measures each model call of one turn. `latest` is the newest request plus its reply."""

    def __init__(self, sandbox, window: int):
        self.sandbox = sandbox
        self.window = window
        self.latest: dict | None = None
        self._fixed: dict[str, int] | None = None
        self._input = 0

    async def on_llm_start(self, context, agent, system_prompt, input_items):
        try:
            if self._fixed is None:
                self._fixed = await self._measure(agent, system_prompt or "")
            self._input = estimate(_text(input_items))
        except Exception:
            logger.warning("context measure failed", exc_info=True)

    async def on_llm_end(self, context, agent, response):
        if self._fixed is None:
            return
        sizes = {**self._fixed, "conversation": self._input + estimate(_text(response.output))}
        self.latest = {
            "usedTokens": sum(sizes.values()),
            "maxTokens": self.window,
            "categories": [{"key": key, "tokens": tokens} for key, tokens in sizes.items()],
        }

    async def _measure(self, agent, system_prompt: str) -> dict[str, int]:
        # The hook gets the agent before sandbox preparation, so bind copies of its capabilities
        # to the turn's sandbox to see the tools and skills list the model is sent.
        caps = clone_capabilities(agent.capabilities)
        for cap in caps:
            cap.bind(self.sandbox)
        manifest = self.sandbox.state.manifest
        skills = 0
        for cap in caps:
            if isinstance(cap, Skills):
                skills += estimate(await cap.instructions(manifest) or "")
        tools = [*agent.tools, *(tool for cap in caps for tool in cap.tools())]
        return {
            "system": max(estimate(system_prompt) - skills, 0),
            "tools": sum(_schema(tool) for tool in tools if tool.name not in SUB_AGENTS),
            "skills": skills,
            "subagents": sum(_schema(tool) for tool in tools if tool.name in SUB_AGENTS),
        }
