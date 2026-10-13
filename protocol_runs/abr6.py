import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.114"
START_PROTOCOL = "Olink Target 96/ 48 v3 Deck Safe"
REVERSE_PROTOCOL = "Reverse Olink Target 96/48 v3 Deck"


def launches(page):
    return (
        Launch(page, START_PROTOCOL, "9/17/26", proceed_to_run=False),
        Launch(page, REVERSE_PROTOCOL, "8/25/26", proceed_to_run=False),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
