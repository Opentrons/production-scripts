"""Per-request identity for orchestrator tools. Not the skill context directory."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class OrchestratorContext:
    user_id: str
    role: str  # manager | developer | operator | admin
    conversation_id: str
    # Web chat: sub-agents run in the background and a later turn reports them (see jobs.py).
    # The CLI has no later turn, so its tools wait for the sub-agent instead.
    background: bool = False
    name: str = ""
    # The user's reply to the ask_question call this turn resumes; ask_question takes it once.
    answers: dict | None = None
