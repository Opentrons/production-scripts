import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.116"
START_PROTOCOL = "Simple Normalize Long with LPD and Single Tip"
REVERSE_PROTOCOL = "Reverse Simple Normalize Long with LPD and Single Tip"


def launches(page):
    return (
        Launch(
            page,
            START_PROTOCOL,
            "9/8/26",
            setup_steps=[
                "CSV File",
                "1_samplevols.csv",
                lambda: page.get_by_role("button", name="Back to previous page"),
            ],
        ),
        Launch(page, REVERSE_PROTOCOL, "9/8/26"),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
