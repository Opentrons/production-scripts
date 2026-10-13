import asyncio

from agent import agent_runner
from utils.launch import Launch
from utils.shift import Shift
from utils.page import connect, reset, wait_for_run_outcome

ROBOT_IP = "10.14.19.111"
START_PROTOCOL = "Minipreps with 96-Channel Pipette (Return Tips) - Short Collar"
REVERSE_PROTOCOL = "Reverse Minipreps with 96-Channel Pipette (Return Tips) - Short Collar"


async def run(hours=None):
    shift = Shift(ROBOT_IP, hours)
    async with connect(ROBOT_IP) as page:
        start = Launch(page, START_PROTOCOL, "8/31/26")
        reverse = Launch(page, REVERSE_PROTOCOL, "8/31/26")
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
