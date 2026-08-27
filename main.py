from agent import agent_runner
import argparse
import robots
import asyncio
import importlib

parser = argparse.ArgumentParser("Connect to a robot")
parser.add_argument("robot", type=str, help="The robot to connect to")
args = parser.parse_args()

mod = importlib.import_module(f"protocol_runs.{args.robot}")

asyncio.run(mod.run())
