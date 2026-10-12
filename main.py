from agent import agent_runner
import argparse
import os
import robots
import asyncio
import importlib

# Under the runner service, use the orchestrator's Bedrock client + model id
# (e.g. us.openai.gpt-6-luna) instead of the gateway default.
if os.environ.get("ABR_ORCHESTRATOR_CONFIG"):
    from abr_orchestrator.model import configure_model, load_config

    configure_model(load_config())

parser = argparse.ArgumentParser("Connect to a robot")
parser.add_argument("robot", type=str, help="The robot to connect to")
args = parser.parse_args()

mod = importlib.import_module(f"protocol_runs.{args.robot}")

asyncio.run(mod.run())
