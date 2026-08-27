import asyncio
from pathlib import Path

from agents import Runner
from agents.run import RunConfig
from agents.sandbox import SandboxRunConfig
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient
from openai.types.responses import ResponseTextDeltaEvent
import requests, shutil, json

import agent_setup
import robot_logs
import zipfile
import logging

from database.db_setup import setup
from database.database import create_chat, add_message, get_history

EXAMPLE_DIR = Path(__file__).resolve().parent
HOST_REPO_DIR = EXAMPLE_DIR / "sandbox"
HOST_SKILLS_DIR = HOST_REPO_DIR / "skills"
LOGS_DIR = HOST_REPO_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
MODEL = "openai.gpt-5.6-terra"
ERROR_AGENT_MAX_TURNS = 50


def build_error_prompt() -> str:
    """
    Build the prompt for the error agent.
    """
    return (
        "Analyze the error on screen and perform the necessary actions to fix it. "
        "Use logs/latest, error.jpg, and the manually provided protocol source "
        "(prefer .py in root) to diagnose, then recover via playwright-cli / "
        "protocol edits as needed."
    )


def build_input(chat_id: str | None, prompt: str):
    """
    Build the input for the agent.
    """
    if not chat_id:
        chat_id = create_chat(title="Error analysis")
    history = get_history(chat_id)
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": prompt})
    add_message(chat_id, "user", prompt)
    return chat_id, messages


def build_summary_prompt() -> str:
    """
    Build the prompt for the summary agent.
    """
    return (
        "Analyze the run logs and protocol intent to provide a summary of the run. "
        "Use logs/latest, protocol_intent.json, and the manually provided protocol source "
        "(prefer .py in root) to diagnose, then recover via playwright-cli / "
        "protocol edits as needed. The summary should be in markdown format."
    )

async def summary_agent(chat_id: str | None = None) -> str:
    """
    Run the summary agent.
    """
    await logging.get_logs()
    await logging.get_protocol()

    prompt = build_summary_prompt()
    chat_id, input_messages = build_input(chat_id, prompt)

    client = UnixLocalSandboxClient()
    session = await client.create(manifest=agent_setup.sandbox_manifest(HOST_REPO_DIR))
    await session.start()

    result = Runner.run_streamed(
        agent_setup.build_summary_agent("openai.gpt-5.6-luna", HOST_REPO_DIR, HOST_SKILLS_DIR),
        input_messages,
        run_config=RunConfig(
            sandbox=SandboxRunConfig(session=session),
            workflow_name="Summary analysis",
        ),
    )
    return result

async def error_agent(chat_id: str | None = None) -> str:
    """
    Run the error agent.
    """
    await logging.get_logs()
    await logging.get_image()
    await logging.get_protocol()

    prompt = build_error_prompt()
    chat_id, input_messages = build_input(chat_id, prompt)

    client = UnixLocalSandboxClient()
    session = await client.create(manifest=agent_setup.sandbox_manifest(HOST_REPO_DIR))
    await session.start()
    await session.exec("playwright-cli", "attach", f"--cdp={test.CDP_URL}")

    result = Runner.run_streamed(
        agent_setup.build_agent("openai.gpt-5.6-luna", HOST_REPO_DIR, HOST_SKILLS_DIR),
        input_messages,
        run_config=RunConfig(
            sandbox=SandboxRunConfig(session=session),
            workflow_name="Error analysis",
        ),
        max_turns=ERROR_AGENT_MAX_TURNS,
    )
    assistant_parts: list[str] = []
    async for event in result.stream_events():
        if event.type == "raw_response_event" and isinstance(
            event.data, ResponseTextDeltaEvent
        ):
            print(event.data.delta, end="", flush=True)
            assistant_parts.append(event.data.delta)
        elif event.type == "agent_updated_stream_event":
            print(f"\n[agent] {event.new_agent.name}", flush=True)
        elif event.type == "run_item_stream_event":
            if event.name == "tool_called":
                raw = getattr(event.item, "raw_item", None)
                tool_name = getattr(raw, "name", None) or type(event.item).__name__
                print(f"\n[tool_called] {tool_name}", flush=True)
            elif event.name == "tool_output":
                raw = getattr(event.item, "raw_item", None)
                tool_name = getattr(raw, "name", None) or "tool"
                output = getattr(event.item, "output", None)
                preview = str(output)
                if len(preview) > 500:
                    preview = preview[:500] + "…"
                print(f"\n[tool_output] {tool_name}: {preview}", flush=True)
    print(flush=True)

    assistant_text = "".join(assistant_parts)
    if assistant_text:
        add_message(chat_id, "assistant", assistant_text)

    print(f"chat_id={chat_id}", flush=True)
    return chat_id

