import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.173"
START_PROTOCOL = "PCR Protocol with TC Auto Sealing Lid"
REVERSE_PROTOCOL = "Reverse BMS PCR Protocol"


def launches(page):
    return (
        Launch(
            page,
            START_PROTOCOL,
            "10/13/26",
            setup_steps=[
                "CSV File",
                "2_samplevols.csv",
                lambda: page.get_by_role("button", name="Back to previous page"),
            ],
            proceed_to_run=True,
        ),
        Launch(page, REVERSE_PROTOCOL, "10/13/26", proceed_to_run=True),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
