import asyncio

from agent import agent_runner
from utils.launch import Launch
from utils.page import connect, reset, wait_for_run_outcome

ROBOT_IP = "10.14.19.73"
START_PROTOCOL = "Flex ZymoBIOMICS Magbead DNA Extraction: Cells"
REVERSE_PROTOCOL = "Reverse Flex ZymoBIOMICS Magbead DNA Extraction: Cells"


async def run():
    async with connect(ROBOT_IP) as page:
        start = Launch(page, START_PROTOCOL, "8/26/26")
        reverse = Launch(page, REVERSE_PROTOCOL, "8/26/26")
        while True:
            for launch in (start, reverse):
                await launch.run()
                if await wait_for_run_outcome(page) == "error":
                    await agent_runner.jira_agent(ROBOT_IP)
                    answer = input("Run ended on Error screen. Continue [y/n]? ")
                    if answer.strip().lower() not in ("y", "yes"):
                        raise SystemExit("terminated by user after error")
                else:
                    await agent_runner.summary_agent(ROBOT_IP, launch.protocol_name)
                await reset(page)


if __name__ == "__main__":
    asyncio.run(run())
