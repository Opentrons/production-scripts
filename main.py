import asyncio
from pathlib import Path

from agents import Runner
from agents.run import RunConfig
from agents.sandbox import SandboxRunConfig
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient
from openai.types.responses import ResponseTextDeltaEvent
import logging
import datetime, requests, os, shutil

import agent_setup
import test
import robot_logs
import zipfile

EXAMPLE_DIR = Path(__file__).resolve().parent
HOST_REPO_DIR = EXAMPLE_DIR / "agent"
HOST_SKILLS_DIR = HOST_REPO_DIR / "skills"
LOGS_DIR = HOST_REPO_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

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

async def error_agent():
    await get_logs()
    get_image()

    client = UnixLocalSandboxClient()
    session = await client.create(manifest=agent_setup.sandbox_manifest(HOST_REPO_DIR))
    await session.start()
    # UI recovery paused — agent focuses on root-cause diagnosis for now.
    # await session.exec("playwright-cli", "attach", f"--cdp={test.CDP_URL}")

    result = Runner.run_streamed(
        agent_setup.build_agent("openai.gpt-5.6-luna", HOST_REPO_DIR, HOST_SKILLS_DIR),
        "Diagnose the root cause of this robot failure using logs/latest, "
        "error.jpg, and the manually provided protocol source (prefer "
        ".py file in root). Do not perform on-device UI actions. Report the root "
        "cause and recommended fix.",
        run_config=RunConfig(
            sandbox=SandboxRunConfig(session=session),
            workflow_name="Error analysis",
        ),
        max_turns=30
    )
    async for event in result.stream_events():
        if event.type == "raw_response_event" and isinstance(event.data, ResponseTextDeltaEvent):
            print(event.data.delta, end="", flush=True)


async def main():
    # Root-cause mode: no ODD/CDP session required (logs + image + protocol).
    # Full drive loop (needs test.connect()) when re-enabling UI recovery:
    # async with test.connect() as page:
    #     while True:
    #         await test.start(page)
    #         if await test.wait_for_run_outcome(page) == "error":
    #             await error_agent()
    #         await test.reset(page)
    #         await test.reverse(page)
    #         if await test.wait_for_run_outcome(page) == "error":
    #             await error_agent()
    #         await test.reset(page)
    await error_agent()


if __name__ == "__main__":
    asyncio.run(main())
