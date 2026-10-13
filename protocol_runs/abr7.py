import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.71"
START_PROTOCOL = "Omega HDQ DNA Extraction: Bacteria"
REVERSE_PROTOCOL = "Reverse Omega HDQ DNA Extraction Reset"


def launches(page):
    return (
        Launch(page, START_PROTOCOL, "10/12/26"),
        Launch(page, REVERSE_PROTOCOL, "10/12/26"),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
