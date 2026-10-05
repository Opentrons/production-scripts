import asyncio

from agent import agent_runner
from utils.launch import Launch
from utils.page import connect, reset, wait_for_run_outcome

ROBOT_IP = "10.14.19.66"
START_PROTOCOL = "Illumina DNA Enrichment v4 with TC Auto Sealing Lid"
REVERSE_PROTOCOL = "Reverse Illumina DNA Enrichment"


async def run():
    async with connect(ROBOT_IP) as page:
        start = Launch(page, START_PROTOCOL, "9/21/26", proceed_to_run=True)
        reverse = Launch(page, REVERSE_PROTOCOL, "9/21/26", proceed_to_run=True)
        while True:
            for launch in (start, reverse):
                await launch.run()
                if await wait_for_run_outcome(page) == "error":
                    await agent_runner.jira_agent(ROBOT_IP)
                else:
                    agent_runner.start_summary_agent(ROBOT_IP, launch.protocol_name)
                await reset(page)


if __name__ == "__main__":
    asyncio.run(run())
