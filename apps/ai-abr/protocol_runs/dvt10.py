import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.113"
START_PROTOCOL = "ABR14 fill column A1"
REVERSE_PROTOCOL = "ABR14 empty column A1"


def launches(page):
    return (
        Launch(
            page,
            START_PROTOCOL,
            "8/7/26",
            confirm_values=False,
            apply_offsets=False,
            proceed_to_run=False,
        ),
        Launch(
            page,
            REVERSE_PROTOCOL,
            "8/7/26",
            confirm_values=False,
            apply_offsets=False,
            proceed_to_run=False,
        ),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
