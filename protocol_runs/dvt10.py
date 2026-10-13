import asyncio

from agent import agent_runner
from utils.launch import Launch
from utils.shift import Shift
from utils.page import connect, reset, wait_for_run_outcome

ROBOT_IP = "10.14.19.113"
START_PROTOCOL = "ABR14 fill column A1"
REVERSE_PROTOCOL = "ABR14 empty column A1"


async def run(hours=None):
    shift = Shift(ROBOT_IP, hours)
    async with connect(ROBOT_IP) as page:
        start = Launch(
            page,
            START_PROTOCOL,
            "8/7/26",
            confirm_values=False,
            apply_offsets=False,
            proceed_to_run=False,
        )
        reverse = Launch(
            page,
            REVERSE_PROTOCOL,
            "8/7/26",
            confirm_values=False,
            apply_offsets=False,
            proceed_to_run=False,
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
