import asyncio

from agent import agent_runner
from utils.launch import Launch
from utils.page import connect, reset, wait_for_run_outcome

ROBOT_IP = "10.14.19.68"
START_PROTOCOL = "Thermo MagMax RNA Extraction: Cells Multi-Channel + Plate Reader NOABRFOLDER"
REVERSE_PROTOCOL = "Reverse Thermo MagMax RNA Extraction: Cells Multi-Channel"


async def run():
    async with connect(ROBOT_IP) as page:
        start = Launch(page, START_PROTOCOL, "6/17/26", proceed_to_run=True)
        reverse = Launch(
            page,
            REVERSE_PROTOCOL,
            "8/24/26",
            confirm_values=False,
            apply_offsets=False,
            proceed_to_run=True,
        )
        while True:
            for launch in (start, reverse):
                await launch.run()
                if await wait_for_run_outcome(page, timeout=600_000) == "error":
                    await agent_runner.jira_agent(ROBOT_IP)
                    raise RuntimeError("run ended on Error screen")
                agent_runner.start_summary_agent(ROBOT_IP, launch.protocol_name)
                await reset(page)


if __name__ == "__main__":
    asyncio.run(run())
