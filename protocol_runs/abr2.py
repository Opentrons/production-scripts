import asyncio

from agent import agent_runner
from utils.launch import Launch
from utils.shift import Shift
from utils.page import connect, reset, wait_for_run_outcome

ROBOT_IP = "10.14.19.173"
START_PROTOCOL = "PCR Protocol with TC Auto Sealing Lid"
REVERSE_PROTOCOL = "Reverse BMS PCR Protocol"


async def run(hours=None):
    shift = Shift(ROBOT_IP, hours)
    async with connect(ROBOT_IP) as page:
        start = Launch(
            page,
            START_PROTOCOL,
            "10/13/26",
            setup_steps=[
                "CSV File",
                "2_samplevols.csv",
                lambda: page.get_by_role("button", name="Back to previous page"),
            ],
            proceed_to_run=True,
        )
        reverse = Launch(page, REVERSE_PROTOCOL, "10/13/26", proceed_to_run=True)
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
