import asyncio

from agent import agent_runner
from logs.token_count import calculate_cost
from utils.launch import Launch
from utils.page import connect, reset, wait_for_run_outcome

ROBOT_IP = "10.14.19.71"
START_PROTOCOL = "Minipreps with 96-Channel Pipette (Return Tips) - Short Collar"
REVERSE_PROTOCOL = "Reverse Minipreps with 96-Channel Pipette (Return Tips) - Short Collar"


async def wait_for_run_complete(page, protocol_name=None):
    if await wait_for_run_outcome(page) == "error":
        await agent_runner.jira_agent(ROBOT_IP)
        answer = input("Run ended on Error screen. Continue [y/n]? ")
        if answer.strip().lower() not in ("y", "yes"):
            raise SystemExit("terminated by user after error")
    response = await agent_runner.summary_agent(ROBOT_IP, protocol_name)
    calculate_cost(response.context_wrapper.usage)


async def run():
    async with connect(ROBOT_IP) as page:
        start = Launch(page, START_PROTOCOL, "8/31/26")
        reverse = Launch(page, REVERSE_PROTOCOL, "8/31/26")
        # This loop is phase-shifted: it picks up a run already in progress on
        # the robot before launching anything itself.
        pending_name = None
        while True:
            await wait_for_run_complete(page, pending_name)
            await reset(page)
            await reverse.run()
            await wait_for_run_complete(page, REVERSE_PROTOCOL)
            await reset(page)
            await start.run()
            pending_name = START_PROTOCOL


if __name__ == "__main__":
    asyncio.run(run())
