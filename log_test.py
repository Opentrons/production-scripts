from logs import log
import asyncio

async def main():
    await log.get_logs("10.14.19.71")

if __name__ == "__main__":
    asyncio.run(main())