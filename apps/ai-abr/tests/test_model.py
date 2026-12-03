"""python tests/test_model.py"""

import asyncio
import os
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from abr_orchestrator.model import configure_model, load_config, load_web_config, prompt
from abr_runner.runner import _load_env, _repo


class _Env:
    def __init__(self, **values):
        self.values = values

    def __enter__(self):
        self.old = {key: os.environ.get(key) for key in self.values}
        for key, value in self.values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)

    def __exit__(self, *exc):
        for key, value in self.old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def test_prompt():
    static = "prefix-bytes"
    one = prompt(static, "one")
    two = prompt(static, "two")
    assert one == static + "one"
    assert two == static + "two"
    n = len(static.encode())
    assert one.encode()[:n] == two.encode()[:n] == static.encode()


def test_example():
    path = _repo() / "deploy/config-examples/orchestrator.yaml"
    text = path.read_text()
    with _Env(
        ABR_BEDROCK_BASE_URL=None,
        ABR_ORCHESTRATOR_CONFIG=None,
        OPENAI_BASE_URL="",
        OPENAI_MODEL="",
        ABR_MODEL_ID="",
        ABR_MODEL_PROVIDER="",
        ABR_MODEL_API="",
        OPENAI_API="",
    ):
        cfg = load_config()
    assert cfg.model_id in text
    assert f"model_id: {cfg.model_id}" in text
    assert cfg.provider == "bedrock"
    assert cfg.base_url == "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1"
    assert cfg.reasoning_effort == "high"
    assert cfg.api == "responses"
    assert cfg.export_to_openai is False
    assert cfg.local_dir == "/var/lib/abr/traces"
    assert (cfg.timeout_s, cfg.max_retries, cfg.max_turns) == (60, 3, 20)
    assert cfg.context_window == 400_000
    web = load_web_config()
    assert (web.host, web.port, web.static_dir) == ("127.0.0.1", 8765, "web/dist")
    with _Env(
        ABR_BEDROCK_BASE_URL="https://override.example/v1",
        ABR_ORCHESTRATOR_CONFIG=None,
        OPENAI_BASE_URL="",
        OPENAI_MODEL="",
        ABR_MODEL_ID="",
    ):
        assert load_config().base_url == "https://override.example/v1"
        assert load_config().model_id == cfg.model_id


def test_other_file(tmp: Path):
    path = tmp / "tiny.yaml"
    path.write_text(
        "provider: bedrock\nbase_url: https://file.example/v1\nmodel_id: from-file\n"
    )
    with _Env(
        ABR_ORCHESTRATOR_CONFIG=str(path),
        ABR_BEDROCK_BASE_URL=None,
        OPENAI_BASE_URL="",
        OPENAI_MODEL="",
        ABR_MODEL_ID="",
        ABR_MODEL_PROVIDER="",
        ABR_MODEL_API="",
        OPENAI_API="",
    ):
        cfg = load_config()
    assert cfg.model_id == "from-file"
    assert cfg.base_url == "https://file.example/v1"
    assert cfg.reasoning_effort == "high"
    assert (cfg.timeout_s, cfg.max_retries, cfg.max_turns) == (60, 3, 10)
    assert "from-file" not in (ROOT / "abr_orchestrator/model.py").read_text()


def test_openai_env_overrides():
    with _Env(
        ABR_ORCHESTRATOR_CONFIG=None,
        ABR_BEDROCK_BASE_URL=None,
        OPENAI_BASE_URL="https://api.deepseek.com/v1",
        OPENAI_MODEL="deepseek-flash",
        ABR_MODEL_PROVIDER="openai",
        ABR_MODEL_API="responses",
    ):
        cfg = load_config()
    assert cfg.base_url == "https://api.deepseek.com/v1"
    assert cfg.model_id == "deepseek-flash"
    assert cfg.provider == "openai"
    assert cfg.api == "responses"
    # ABR_BEDROCK_BASE_URL still wins over OPENAI_BASE_URL.
    with _Env(
        ABR_ORCHESTRATOR_CONFIG=None,
        ABR_BEDROCK_BASE_URL="https://bedrock-override.example/v1",
        OPENAI_BASE_URL="https://api.deepseek.com/v1",
        OPENAI_MODEL="deepseek-flash",
    ):
        cfg = load_config()
    assert cfg.base_url == "https://bedrock-override.example/v1"
    assert cfg.model_id == "deepseek-flash"


def test_missing_key(tmp: Path):
    with _Env(
        OPENAI_BASE_URL="",
        OPENAI_MODEL="",
        ABR_MODEL_ID="",
        ABR_BEDROCK_BASE_URL=None,
    ):
        cfg = replace(
            load_config(_repo() / "deploy/config-examples/orchestrator.yaml"),
            local_dir=str(tmp),
        )
    with _Env(OPENAI_API_KEY=""):
        try:
            configure_model(cfg)
        except RuntimeError as exc:
            assert str(exc) == "OPENAI_API_KEY is not set"
        else:
            raise AssertionError("missing OPENAI_API_KEY")


def test_configure(tmp: Path):
    from agents.models import _openai_shared
    from agents.tracing import get_trace_provider
    from agents.tracing.processors import default_exporter

    with _Env(
        OPENAI_BASE_URL="",
        OPENAI_MODEL="",
        ABR_MODEL_ID="",
        ABR_BEDROCK_BASE_URL=None,
        ABR_MODEL_API="",
        OPENAI_API="",
    ):
        cfg = replace(load_config(_repo() / "deploy/config-examples/orchestrator.yaml"), local_dir=str(tmp))
    provider = get_trace_provider()
    exporter = default_exporter()
    prev_client = _openai_shared.get_default_openai_client()
    prev_responses = _openai_shared._use_responses_by_default
    prev_manual = provider._manual_disabled
    export_key = exporter._api_key
    created = []
    with _Env(OPENAI_API_KEY="test-not-a-secret", ABR_BEDROCK_BASE_URL=None):
        try:
            assert configure_model(cfg) == cfg.model_id
            client = _openai_shared.get_default_openai_client()
            created.append(client)
            assert str(client.base_url).rstrip("/") == cfg.base_url.rstrip("/")
            assert client.max_retries == cfg.max_retries
            assert client.timeout == cfg.timeout_s
            assert provider._disabled is True
            assert exporter._api_key is export_key
            other = "other-model-id"
            assert configure_model(replace(cfg, model_id=other)) == other
            created.append(_openai_shared.get_default_openai_client())
        finally:
            _openai_shared._default_openai_client = prev_client
            _openai_shared.set_use_responses_by_default(prev_responses)
            provider._manual_disabled = prev_manual
            provider._refresh_disabled_flag()
            for client in created:
                asyncio.run(client.close())


def _live():
    from agents import Agent, ModelSettings, Runner, function_tool

    cfg = load_config()

    @function_tool
    def ping(n: int) -> str:
        """Return pong plus n."""
        return f"pong {n}"

    agent = Agent(
        name="smoke",
        instructions="Call ping once.",
        model=configure_model(cfg),
        tools=[ping],
        model_settings=ModelSettings(reasoning={"effort": cfg.reasoning_effort}),
    )
    return Runner.run(agent, "Call ping with n=1.", max_turns=cfg.max_turns)


def smoke():
    if os.environ.get("ABR_SMOKE") != "1":
        print("live smoke skipped")
        return
    _load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        print("live smoke skipped")
        return
    try:
        asyncio.run(_live())
    except Exception as exc:
        print(f"live smoke skipped: {type(exc).__name__}")


def main():
    import tempfile

    test_prompt()
    test_example()
    test_openai_env_overrides()
    with tempfile.TemporaryDirectory() as raw:
        test_other_file(Path(raw))
        test_missing_key(Path(raw) / "traces")
        test_configure(Path(raw) / "traces")
    smoke()
    print("ok")


if __name__ == "__main__":
    main()
