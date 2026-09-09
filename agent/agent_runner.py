import asyncio
from pathlib import Path

from agents import Runner
from agents.run import RunConfig
from agents.sandbox import SandboxRunConfig
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient
from openai.types.responses import ResponseTextDeltaEvent
import requests, shutil, json

from agent import agent_setup, build_prompts
from database import db_setup, database
from logs import log
from logs.token_count import calculate_cost
from logs.artifact_cache import ensure_artifacts

EXAMPLE_DIR = Path(__file__).resolve().parent
HOST_REPO_DIR = EXAMPLE_DIR.parent / "sandbox"
HOST_SKILLS_DIR = HOST_REPO_DIR / "skills"
LOGS_DIR = HOST_REPO_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
MODEL = "openai.gpt-5.6-terra"
ERROR_AGENT_MAX_TURNS = 50
SUMMARY_AGENT_MAX_TURNS = 100


async def summary_agent(robot_ip: str) -> str:
    """
    Run the summary agent.
    """
    await ensure_artifacts(robot_ip, need_image=True)

    prompt = build_prompts.build_summary_prompt()
    chat_id = database.create_chat(title="Summary analysis")
    database.add_message(chat_id, "user", prompt)

    client = UnixLocalSandboxClient()
    session = await client.create(manifest=agent_setup.sandbox_manifest(HOST_REPO_DIR))
    await session.start()

    result = Runner.run_streamed(
        agent_setup.build_summary_agent("openai.gpt-5.6-luna", HOST_REPO_DIR, HOST_SKILLS_DIR),
        prompt,
        run_config=RunConfig(
            sandbox=SandboxRunConfig(session=session),
            workflow_name="Summary analysis",
        ),
        max_turns=SUMMARY_AGENT_MAX_TURNS,
    )
    async for event in result.stream_events():
        if event.type == "raw_response_event" and isinstance(
            event.data, ResponseTextDeltaEvent
        ):
            print(event.data.delta, end="", flush=True)   
    print(flush=True)
    return result


async def error_agent(robot_ip: str, chat_id: str | None = None, CDP_URL: str = None) -> str:
    """
    Run the error agent.
    """
    await ensure_artifacts(robot_ip, need_image=True)

    prompt = build_prompts.build_error_prompt()
    chat_id, input_messages = build_prompts.build_input(chat_id, prompt)

    client = UnixLocalSandboxClient()
    session = await client.create(manifest=agent_setup.sandbox_manifest(HOST_REPO_DIR))
    await session.start()
    await session.exec("playwright-cli", "attach", f"--cdp={CDP_URL}")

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


async def jira_agent(robot_ip: str) -> str:
    """
    Run the Jira agent.
    """
    await ensure_artifacts(robot_ip, need_image=False)

    prompt = build_prompts.build_jira_prompt()
    chat_id = database.create_chat(title="Jira ticket")
    database.add_message(chat_id, "user", prompt)

    client = UnixLocalSandboxClient()
    session = await client.create(manifest=agent_setup.sandbox_manifest(HOST_REPO_DIR))
    await session.start()

    result = Runner.run_streamed(
        agent_setup.build_jira_agent("openai.gpt-5.6-luna", HOST_REPO_DIR, HOST_SKILLS_DIR),
        prompt,
        run_config=RunConfig(
            sandbox=SandboxRunConfig(session=session),
            workflow_name="Jira ticket",
        ),
    )
    async for event in result.stream_events():
        if event.type == "raw_response_event" and isinstance(
            event.data, ResponseTextDeltaEvent
        ):
            print(event.data.delta, end="", flush=True)
    print(flush=True)
    return result

async def general_agent(robot_ip: str, prompt: str | None = None) -> str:
    """
    Run the general agent.

    ``prompt`` is the human command for the ODD. Pass it from the CLI;
    if omitted, ``build_general_prompt`` asks on stdin.
    """
    prompt = build_prompts.build_general_prompt(prompt)
    chat_id = database.create_chat(title="General agent")
    database.add_message(chat_id, "user", prompt)
    
    client = UnixLocalSandboxClient()
    session = await client.create(manifest=agent_setup.sandbox_manifest(HOST_REPO_DIR))
    await session.start()

    result = Runner.run_streamed(
        agent_setup.build_general_agent("openai.gpt-5.6-luna", HOST_REPO_DIR, HOST_SKILLS_DIR),
        prompt,
        run_config=RunConfig(
            sandbox=SandboxRunConfig(session=session),
            workflow_name="General agent",
        ),
    )
    async for event in result.stream_events():
        if event.type == "raw_response_event" and isinstance(
            event.data, ResponseTextDeltaEvent
        ):
            print(event.data.delta, end="", flush=True)
    print(flush=True)
    return result