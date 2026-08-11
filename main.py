import agent_setup
from pathlib import Path
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient
from openai.types.responses import ResponseTextDeltaEvent
from agents.sandbox import Manifest
import asyncio
import test


EXAMPLE_DIR = Path(__file__).resolve().parent
HOST_REPO_DIR = EXAMPLE_DIR / "agent"
HOST_SKILLS_DIR = HOST_REPO_DIR / "skills"

async def run(page):
    if test.error(page):
        await agent()
    else:
        test.run()

async def agent():
    client = UnixLocalSandboxClient()
    session = await client.create(manifest=Manifest(root=str(HOST_REPO_DIR)))
    await session.start()
    await session.exec("playwright-cli", "attach", "--cdp=http://10.14.19.113:9223")
    result = agent_setup.Runner.run_streamed(
        agent_setup.build_agent("openai.gpt-5.6-luna", HOST_REPO_DIR, HOST_SKILLS_DIR),
        "Analyze the error on screen and fix it",
        run_config=agent_setup.RunConfig(
            sandbox=agent_setup.SandboxRunConfig(client=UnixLocalSandboxClient()),
            workflow_name="Sandbox coding example",
        ),
    )
    async for event in result.stream_events():
        if event.type == "raw_response_event" and isinstance(event.data, ResponseTextDeltaEvent):
            print(event.data.delta, end="", flush=True)
            
async def main():
    await run()


if __name__ == "__main__":
    asyncio.run(main())