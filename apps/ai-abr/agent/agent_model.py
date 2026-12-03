"""Model id the sub-agents (summary, jira, error, ...) run on.

Standalone runs keep the gateway id. The orchestrator replaces it with its own
configured id, because it points the process-wide client at Bedrock and the
gateway id is not valid there.
"""

DEFAULT = "openai.gpt-5.6-luna"
_SOL = "gpt-6.1-sol"
TERRA = "gpt-6.1-terra"
_current = DEFAULT


def get() -> str:
    return _current


def use(model_id: str) -> None:
    global _current
    _current = model_id


def on_host(model: str) -> str:
    """``model`` (like gpt-6.1-sol) as an id the client configure_model installed accepts.

    Bedrock inference profiles are ``us.openai.*``. The mantle gateway is
    ``openai.*``. A hardcoded id from the other host is rejected.
    """
    prefix = "us.openai." if _current.startswith("us.") else "openai."
    return prefix + model


def release_change_model() -> str:
    """GPT 6.1 Sol, checked before any GitHub call."""
    return on_host(_SOL)
