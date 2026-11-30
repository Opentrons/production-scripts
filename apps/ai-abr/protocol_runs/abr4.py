import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.66"
START_PROTOCOL = "Illumina DNA Enrichment v4 with TC Auto Sealing Lid"
REVERSE_PROTOCOL = "Reverse Illumina DNA Enrichment"


def launches(page):
    return (
        Launch(page, START_PROTOCOL, "9/21/26", proceed_to_run=True),
        Launch(page, REVERSE_PROTOCOL, "9/21/26", proceed_to_run=True),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
