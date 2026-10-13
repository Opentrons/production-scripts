import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.111"
START_PROTOCOL = "Minipreps with 96-Channel Pipette (Return Tips) - Short Collar"
REVERSE_PROTOCOL = "Reverse Minipreps with 96-Channel Pipette (Return Tips) - Short Collar"


def launches(page):
    return (
        Launch(page, START_PROTOCOL, "8/31/26"),
        Launch(page, REVERSE_PROTOCOL, "8/31/26"),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
