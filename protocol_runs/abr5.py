import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.67"
START_PROTOCOL = "MiSeq Library Preparation Protocol"
REVERSE_PROTOCOL = "Reverse MiSeq Library Preparation"


def launches(page):
    return (
        Launch(page, START_PROTOCOL, "10/6/26", confirm_values=True, proceed_to_run=True),
        Launch(page, REVERSE_PROTOCOL, "10/6/26", confirm_values=True, proceed_to_run=True),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
