import agent
from pathlib import Path
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient
from openai.types.responses import ResponseTextDeltaEvent
from agents.sandbox import Manifest
import asyncio

EXAMPLE_DIR = Path(__file__).resolve().parent
HOST_REPO_DIR = EXAMPLE_DIR / "agent"
HOST_SKILLS_DIR = HOST_REPO_DIR / "skills"

async def main():
    client = UnixLocalSandboxClient()
    session = await client.create(manifest=Manifest(root=str(HOST_REPO_DIR)))
    await session.start()
    await session.exec("playwright-cli", "attach", "--cdp=http://10.14.19.113:9223")
    result = agent.Runner.run_streamed(
        agent.build_agent("openai.gpt-5.6-luna", HOST_REPO_DIR, HOST_SKILLS_DIR),
        "Create a .md file explaining who you are and what you are doing.",
        run_config=agent.RunConfig(
            sandbox=agent.SandboxRunConfig(client=UnixLocalSandboxClient()),
            workflow_name="Sandbox coding example",
        ),
    )
    async for event in result.stream_events():
        if event.type == "raw_response_event" and isinstance(event.data, ResponseTextDeltaEvent):
            print(event.data.delta, end="", flush=True)
    



if __name__ == "__main__":
    asyncio.run(main())