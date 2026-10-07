"""Per-request identity for orchestrator tools. Not the skill context directory."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class OrchestratorContext:
    user_id: str
    role: str  # manager | developer | operator | admin
    conversation_id: str
