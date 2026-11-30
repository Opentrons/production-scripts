from agent import agent_runner
import argparse
import os
import asyncio
import importlib
from utils.shift import MODES
from utils.checkpoint import STARTS

# Under the runner service, use the orchestrator's Bedrock client + model id
# (e.g. us.openai.gpt-6-luna) instead of the gateway default.
if os.environ.get("ABR_ORCHESTRATOR_CONFIG"):
    from abr_orchestrator.model import configure_model, load_config

    configure_model(load_config())

parser = argparse.ArgumentParser("Connect to a robot")
parser.add_argument("robot", type=str, help="The robot to connect to")
parser.add_argument("mode", nargs="?", default="24/7", choices=list(MODES), help="24/7 loops forever; 12/7 stops after 12 hours")
parser.add_argument("start", nargs="?", choices=STARTS, help="forward (default), reverse, resume from the checkpoint, or next (the protocol that did not run last)")
args = parser.parse_args()

if args.robot.startswith("custom-"):
    from utils import custom_driver

    mod = custom_driver.load(args.robot)
else:
    mod = importlib.import_module(f"protocol_runs.{args.robot}")

asyncio.run(mod.run(hours=MODES[args.mode], start=args.start))
