from agent import agent_runner

import argparse
import asyncio

async def test_general_agent(robot_ip: str, prompt: str | None):
    result = await agent_runner.general_agent(robot_ip, prompt)
    print(result)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the general ODD agent")
    parser.add_argument(
        "prompt",
        nargs="?",
        default=None,
        help="Natural-language command for the Flex ODD (omit to type it interactively)",
    )
    parser.add_argument(
        "--robot-ip",
        default="10.14.19.116",
        help="Robot IP (default: 10.14.19.116)",
    )
    args = parser.parse_args()
    asyncio.run(test_general_agent(args.robot_ip, args.prompt))
