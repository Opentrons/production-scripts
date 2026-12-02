"""Bedrock model setup for the ABR orchestrator."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from agents import set_default_openai_api, set_default_openai_client, set_tracing_disabled
from openai import AsyncOpenAI

from abr_runner.runner import _load_env, _repo


@dataclass
class WebConfig:
    host: str = "127.0.0.1"
    port: int = 8765
    static_dir: str = "web/dist"


@dataclass
class Config:
    provider: str
    base_url: str
    model_id: str
    reasoning_effort: str = "high"
    api: str = "responses"
    export_to_openai: bool = False
    local_dir: str = "/var/lib/abr/traces"
    timeout_s: float = 60
    max_retries: int = 3
    max_turns: int = 10
    context_window: int = 400_000


def prompt(static: str, dynamic: str) -> str:
    return static + dynamic


def _parse(text: str) -> dict[str, str]:
    """One level of `section:` / `key: value`. Not a YAML parser."""
    out: dict[str, str] = {}
    section = ""
    for raw in text.splitlines():
        line = raw.split("#", 1)[0]
        if not line.strip():
            continue
        key, sep, val = line.strip().partition(":")
        if not sep:
            continue
        key, val = key.strip(), val.strip().strip("\"'")
        if line[:1] not in " \t":
            if not val:
                section = key
                continue
            section = ""
        out[f"{section}.{key}" if section else key] = val
    return out


def _pick(raw: dict[str, str], *names: str) -> str | None:
    for name in names:
        val = raw.get(name)
        if val:
            return val
    return None


def _env(*names: str) -> str | None:
    """First non-empty environment value, after stripping whitespace."""
    for name in names:
        val = os.environ.get(name)
        if val and val.strip():
            return val.strip()
    return None


def load_config(path: Path | None = None) -> Config:
    _load_env()
    if path is None:
        env = os.environ.get("ABR_ORCHESTRATOR_CONFIG")
        path = Path(env) if env else _repo() / "deploy/config-examples/orchestrator.yaml"
    raw = _parse(Path(path).read_text())
    base = _env("ABR_BEDROCK_BASE_URL", "OPENAI_BASE_URL") or _pick(raw, "model.base_url", "base_url")
    provider = _env("ABR_MODEL_PROVIDER") or _pick(raw, "model.provider", "provider")
    model_id = _env("OPENAI_MODEL", "ABR_MODEL_ID") or _pick(raw, "model.model_id", "model_id")
    if not provider or not base or not model_id:
        raise ValueError("orchestrator config needs provider, base_url, and model_id")
    fields: dict = {"provider": provider, "base_url": base, "model_id": model_id}
    for name, val in (
        ("reasoning_effort", _pick(raw, "model.reasoning_effort", "reasoning_effort")),
        ("api", _env("ABR_MODEL_API", "OPENAI_API") or _pick(raw, "model.api", "api")),
        ("local_dir", _pick(raw, "tracing.local_dir", "local_dir")),
    ):
        if val:
            fields[name] = val
    export = _pick(raw, "tracing.export_to_openai", "export_to_openai")
    if export is not None:
        fields["export_to_openai"] = export.lower() in {"1", "true", "yes"}
    for name, cast in (
        ("timeout_s", float),
        ("max_retries", int),
        ("max_turns", int),
        ("context_window", int),
    ):
        val = _pick(raw, f"model.{name}", name)
        if val is not None:
            fields[name] = cast(val)
    return Config(**fields)


def load_web_config(path: Path | None = None) -> WebConfig:
    """Read the `web:` section. Unknown to load_config; same one-level parser."""
    if path is None:
        env = os.environ.get("ABR_ORCHESTRATOR_CONFIG")
        path = Path(env) if env else _repo() / "deploy/config-examples/orchestrator.yaml"
    raw = _parse(Path(path).read_text()) if Path(path).is_file() else {}
    host = os.environ.get("ABR_WEB_HOST") or _pick(raw, "web.host") or "127.0.0.1"
    port_text = os.environ.get("ABR_WEB_PORT") or _pick(raw, "web.port") or "8765"
    static_dir = _pick(raw, "web.static_dir") or "web/dist"
    return WebConfig(host=host, port=int(port_text), static_dir=static_dir)


def configure_model(cfg: Config) -> str:
    # Short-lived Bedrock keys are a rotated OPENAI_API_KEY in .env.
    _load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is not set")
    if cfg.api not in {"responses", "chat_completions"}:
        raise ValueError("api must be responses or chat_completions")
    client = AsyncOpenAI(
        base_url=cfg.base_url,
        api_key=os.environ["OPENAI_API_KEY"],
        timeout=cfg.timeout_s,
        max_retries=cfg.max_retries,
    )
    set_default_openai_client(client, use_for_tracing=False)
    set_default_openai_api(cfg.api)
    # The client above is shared by every sub-agent, so they must use its model id too.
    from agent import agent_model

    agent_model.use(cfg.model_id)
    # ponytail: export off only. The JSONL processor is phase 8.
    set_tracing_disabled(True)
    return cfg.model_id
