import asyncio
from pathlib import Path

from agents import Runner
from agents.run import RunConfig
from agents.sandbox import SandboxRunConfig
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient
from openai.types.responses import ResponseTextDeltaEvent
import requests, shutil, json

import agent_setup
import test
import robot_logs
import zipfile

from database.db_setup import setup
from database.database import create_chat, add_message, get_history

EXAMPLE_DIR = Path(__file__).resolve().parent
HOST_REPO_DIR = EXAMPLE_DIR / "agent"
HOST_SKILLS_DIR = HOST_REPO_DIR / "skills"
LOGS_DIR = HOST_REPO_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
MODEL = "openai.gpt-5.6-terra"
ERROR_AGENT_MAX_TURNS = 50


def build_error_prompt() -> str:
    return (
        "Analyze the error on screen and perform the necessary actions to fix it. "
        "Use logs/latest, error.jpg, and the manually provided protocol source "
        "(prefer .py in root) to diagnose, then recover via playwright-cli / "
        "protocol edits as needed."
    )


def build_input(chat_id: str | None, prompt: str):
    if not chat_id:
        chat_id = create_chat(title="Error analysis")
    history = get_history(chat_id)
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": prompt})
    add_message(chat_id, "user", prompt)
    return chat_id, messages


async def get_logs():
    latest = LOGS_DIR / "latest"
    if latest.exists():
        shutil.rmtree(latest)
    latest.mkdir(parents=True)

    zip_path = Path(robot_logs.get_logs(latest, test.ROBOT_IP))
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(latest)

def get_image():
    headers = {"opentrons-version": "*"}
    base = f"http://{test.ROBOT_IP}:31950"
    run_id = requests.get(
        f"{base}/runs", headers=headers, params={"pageLength": 1}, timeout=10
    ).json()["data"][0]["id"]
    image_id = requests.get(
        f"{base}/dataFiles/{run_id}/images", headers=headers, timeout=10
    ).json()["data"][0]["id"]
    image = requests.get(
        f"{base}/dataFiles/{image_id}/download", headers=headers, timeout=30
    )
    image.raise_for_status()
    (HOST_REPO_DIR / "error.jpg").write_bytes(image.content)
    return image.content

def get_protocol():
    headers = {"opentrons-version": "*"}
    base = f"http://{test.ROBOT_IP}:31950"
    run = requests.get(
        f"{base}/runs", headers=headers, params={"pageLength": 1}, timeout=10
    ).json()["data"][0]
    protocol = requests.get(
        f"{base}/protocols/{run['protocolId']}", headers=headers, timeout=10
    ).json()["data"]
    analysis_id = protocol["analysisSummaries"][-1]["id"]
    analysis = requests.get(
        f"{base}/protocols/{protocol['id']}/analyses/{analysis_id}/asDocument",
        headers=headers,
        timeout=30,
    ).json()
    (HOST_REPO_DIR / "protocol_intent.json").write_text(
        json.dumps(
            {
                "protocol_id": protocol["id"],
                "created_at": protocol["createdAt"],
                "files": protocol["files"],
                "commands": [
                    {"commandType": c["commandType"], "params": c["params"]}
                    for c in analysis["commands"]
                    if c["commandType"].startswith("load")
                    or c["commandType"] == "configureNozzleLayout"
                ],
            },
            indent=2,
        )
    )

async def error_agent(chat_id: str | None = None) -> str:
    await get_logs()
    get_image()
    get_protocol()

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

async def main():
    setup()
    # None = new chat; set a prior chat_id string to continue that conversation.
    chat_id = None
    async with test.connect() as page:
        while True:
            await test.start(page)
            if await test.wait_for_run_outcome(page) == "error":
                chat_id = await error_agent(chat_id=chat_id)
            await test.reset(page)
            await test.reverse(page)
            if await test.wait_for_run_outcome(page) == "error":
                chat_id = await error_agent(chat_id=chat_id)
            await test.reset(page)

if __name__ == "__main__":
    asyncio.run(main())
