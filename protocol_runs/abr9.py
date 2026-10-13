import asyncio

from agent import agent_runner
from utils.launch import Launch
from utils.shift import Shift
from utils.page import connect, reset, wait_for_run_outcome

ROBOT_IP = "10.14.19.68"
START_PROTOCOL = "Thermo MagMax RNA Extraction: Cells Multi-Channel + Plate Reader NOABRFOLDER"
REVERSE_PROTOCOL = "Reverse Thermo MagMax RNA Extraction: Cells Multi-Channel"


async def run(hours=None):
    shift = Shift(ROBOT_IP, hours)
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
                if not await shift.fits(launch.protocol_name):
                    return
                await launch.run()
                if await wait_for_run_outcome(page) == "error":
                    await agent_runner.file_jira(ROBOT_IP)
                else:
                    agent_runner.start_summary_agent(ROBOT_IP, launch.protocol_name)
                await reset(page)


if __name__ == "__main__":
    asyncio.run(run())
