import asyncio

from utils.launch import Launch
from utils.soak import soak

ROBOT_IP = "10.14.19.68"
START_PROTOCOL = "Thermo MagMax RNA Extraction: Cells Multi-Channel + Plate Reader NOABRFOLDER"
REVERSE_PROTOCOL = "Reverse Thermo MagMax RNA Extraction: Cells Multi-Channel"


def launches(page):
    return (
        Launch(page, START_PROTOCOL, "6/17/26", proceed_to_run=True),
        Launch(
            page,
            REVERSE_PROTOCOL,
            "8/24/26",
            confirm_values=False,
            apply_offsets=False,
            proceed_to_run=True,
        ),
    )


async def run(hours=None, start=None):
    await soak(ROBOT_IP, launches, hours, start)


if __name__ == "__main__":
    asyncio.run(run())
