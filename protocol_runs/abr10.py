import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.73"
START_PROTOCOL = "Flex ZymoBIOMICS Magbead DNA Extraction: Cells"
REVERSE_PROTOCOL = "Reverse Flex ZymoBIOMICS Magbead DNA Extraction: Cells"


def launches(page):
    return (
        Launch(page, START_PROTOCOL, "8/26/26"),
        Launch(page, REVERSE_PROTOCOL, "8/26/26"),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
