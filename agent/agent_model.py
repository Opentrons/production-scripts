"""Model id the sub-agents (summary, jira, error, ...) run on.

Standalone runs keep the gateway id. The orchestrator replaces it with its own
configured id, because it points the process-wide client at Bedrock and the
gateway id is not valid there.
"""

DEFAULT = "openai.gpt-5.6-luna"
# This gateway rejects the us.openai.* inference-profile prefix. The release agent
# alone uses GPT 6.1 Sol.
RELEASE_CHANGE = "openai.gpt-6.1-sol"
_current = DEFAULT


def get() -> str:
    return _current


def use(model_id: str) -> None:
    global _current
    _current = model_id
