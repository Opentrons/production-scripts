"""The forward/reverse loop every driver runs. utils.checkpoint records where it is."""

import asyncio
import os
import traceback

import requests

from abr_runner import runner
from agent import agent_runner
from utils.checkpoint import LEGS, load_checkpoint, resume_point, save
from utils.page import connect, on_run_screen, reset, wait_for_run_outcome
from utils.shift import Shift


def _robot_get(robot_ip, path):
    response = requests.get(f"http://{robot_ip}:31950{path}", headers={"opentrons-version": "*"}, timeout=10)
    response.raise_for_status()
    return response.json()


def record_outcome(robot_ip, where, outcome):
    """Save the outcome and the robot's software version in the registry. Never raises."""
    try:
        state = runner._state()
        if not (state / "registry.db").is_file():
            return
        health, latest = {}, {}
        try:
            health = _robot_get(robot_ip, "/health")
            latest = (_robot_get(robot_ip, "/runs?pageLength=1").get("data") or [{}])[-1]
        except (requests.RequestException, ValueError) as exc:
            print(f"outcome recorded without robot details: {exc}", flush=True)
        runner.record_outcome(
            state,
            robot_ip,
            outcome,
            protocol_name=where.get("protocol"),
            leg=where.get("leg"),
            driver_run_id=os.environ.get("ABR_RUN_ID"),
            health=health,
            robot_run=latest,
        )
        print(f"outcome {outcome} on software {health.get('api_version') or 'unknown'}", flush=True)
    except Exception:
        print("could not record the protocol outcome; protocol loop continues", flush=True)
        traceback.print_exc()


async def soak(robot_ip, launches, hours=None, start=None):
    """launches(page) returns the (forward, reverse) Launch pair."""
    shift = Shift(robot_ip, hours)
    leg, phase = resume_point(load_checkpoint(robot_ip), start)
    print(f"starting the {LEGS[leg]} leg at {phase} ({start or 'forward'})", flush=True)
    async with connect(robot_ip, reset_first=phase == "launch") as page:
        legs = launches(page)
        where = {}
        try:
            while True:
                launch = legs[leg]
                where = {"leg": LEGS[leg], "protocol": launch.protocol_name}
                launched = False
                if phase == "launch":
                    save(robot_ip, **where, phase="launch")
                    if not await shift.fits(launch.protocol_name):
                        return
                    await launch.run()
                    launched = True
                if launched or await on_run_screen(page):
                    save(robot_ip, **where, phase="run")
                    outcome = await wait_for_run_outcome(page)
                    save(robot_ip, **where, phase="report", outcome=outcome)
                    await asyncio.to_thread(record_outcome, robot_ip, where, outcome)
                    if outcome == "error":
                        await agent_runner.file_jira(robot_ip)
                    else:
                        agent_runner.start_summary_agent(robot_ip, launch.protocol_name)
                else:
                    print(f"no run on the screen; the {LEGS[leg]} run already ended", flush=True)
                save(robot_ip, **where, phase="reset")
                await reset(page)
                leg, phase = 1 - leg, "launch"
        except Exception as exc:
            save(robot_ip, **{
                **(load_checkpoint(robot_ip) or {}),
                **where,
                "step": getattr(legs[leg], "step", None),
                "error": f"{type(exc).__name__}: {exc}"[:1000],
                "traceback": traceback.format_exc()[-3000:],
            })
            raise
