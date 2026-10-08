"""Model id the sub-agents (summary, jira, error, ...) run on.

Standalone runs keep the gateway id. The orchestrator replaces it with its own
configured id, because it points the process-wide client at Bedrock and the
gateway id is not valid there.
"""

DEFAULT = "openai.gpt-5.6-luna"
_current = DEFAULT


def get() -> str:
    return _current


def use(model_id: str) -> None:
    global _current
    _current = model_id
