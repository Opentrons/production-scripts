#from agent import agent_runner
import argparse
import robots

parser = argparse.ArgumentParser("Connect to a robot")
parser.add_argument("robot", type=str, help="The robot to connect to")
args = parser.parse_args()

CDP_URL = robots.robots[args.robot]
print(f"Connecting to {args.robot} at {CDP_URL}")