"""The forward/reverse loop every driver runs. utils.checkpoint records where it is.

With ABR_RELEASE set (an automation after a new release), the robot is put on that release first.
"""

import asyncio
import os
import traceback

import requests

from abr_orchestrator.robots_api import _protocol_name
from abr_runner import runner
from agent import agent_runner
from utils.checkpoint import LEGS, load_checkpoint, resume_point, save
from utils.page import connect, on_run_screen, reset, wait_for_run_outcome
from utils.shift import Shift
from utils.update import update_robot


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
        health, latest, commands = {}, {}, None
        try:
            health = _robot_get(robot_ip, "/health")
            latest = (_robot_get(robot_ip, "/runs?pageLength=1").get("data") or [{}])[-1]
            if latest.get("id"):
                meta = _robot_get(robot_ip, f"/runs/{latest['id']}/commands?pageLength=1").get("meta") or {}
                commands = meta.get("totalLength")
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
        if latest.get("startedAt") and latest.get("completedAt"):
            latest["protocolName"] = where.get("protocol")
            runner.record_run_stats(state, robot_ip, latest, outcome, health=health, command_count=commands)
        print(f"outcome {outcome} on software {health.get('api_version') or 'unknown'}", flush=True)
    except Exception:
        print("could not record the protocol outcome; protocol loop continues", flush=True)
        traceback.print_exc()


def leg_after_last_run(robot_ip, forward_name, reverse_name) -> int:
    """0 or 1: the protocol that did not run last on the robot. 0 if that cannot be read."""
    try:
        latest = (_robot_get(robot_ip, "/runs?pageLength=1").get("data") or [None])[-1] or {}
        protocol_id = latest.get("protocolId")
        name = _protocol_name(_robot_get(robot_ip, f"/protocols/{protocol_id}")) if protocol_id else None
    except (requests.RequestException, ValueError) as exc:
        print(f"could not read the last run on {robot_ip} ({exc}); starting forward", flush=True)
        return 0
    if name == forward_name:
        print(f"last run was {name!r}; starting reverse", flush=True)
        return 1
    if name == reverse_name:
        print(f"last run was {name!r}; starting forward", flush=True)
        return 0
    print(f"last run {name!r} matches neither protocol; starting forward", flush=True)
    return 0


class RecoveryPause(RuntimeError):
    """The run is paused in error recovery. A person (or the error agent) acts before the loop goes on."""


LOOPS = ("forward_reverse", "single_repeat", "once")


async def soak(robot_ip, launches, hours=None, start=None, *, loop="forward_reverse", summary=True, jira=True):
    """launches(page) returns the (forward, reverse) Launch pair, or one Launch for single_repeat.

    loop: forward_reverse alternates the two; single_repeat runs the one protocol over and over;
    once runs each protocol once and returns. summary/jira turn off the agent after a completed
    or failed run.

    A run that pauses in error recovery is ticketed, then the driver stops with RecoveryPause instead
    of cancelling it. Resuming waits for that run to end; its first outcome is not ticketed again.
    """
    if loop not in LOOPS:
        raise ValueError(f"loop must be one of {LOOPS}")
    if os.environ.get("ABR_RELEASE"):
        await asyncio.to_thread(update_robot, robot_ip, os.environ["ABR_RELEASE"])
    shift = Shift(robot_ip, hours)
    checkpoint = load_checkpoint(robot_ip)
    leg, phase = resume_point(checkpoint, start)
    ticketed = start == "resume" and (checkpoint or {}).get("phase") == "recovery"
    async with connect(robot_ip, reset_first=phase == "launch") as page:
        legs = launches(page)
        leg %= len(legs)
        if start == "next" and len(legs) == 2:
            leg = await asyncio.to_thread(
                leg_after_last_run, robot_ip, legs[0].protocol_name, legs[1].protocol_name
            )
            phase = "launch"
        print(f"starting the {LEGS[leg]} leg at {phase} ({start or 'forward'})", flush=True)
        where = {}
        finished = 0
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
                    save(robot_ip, **where, phase="recovery" if ticketed else "run")
                    outcome = await wait_for_run_outcome(page)
                    paused = outcome == "recovery"
                    if paused:
                        outcome = "error"
                    save(robot_ip, **where, phase="recovery" if paused else "report", outcome=outcome)
                    await asyncio.to_thread(record_outcome, robot_ip, where, outcome)
                    if outcome == "completed":
                        if summary:
                            agent_runner.start_summary_agent(robot_ip, launch.protocol_name)
                    elif not ticketed and jira:
                        await agent_runner.file_jira(robot_ip)
                    if paused:
                        raise RecoveryPause(
                            f"the {LEGS[leg]} run ({launch.protocol_name}) on {robot_ip} is paused in error "
                            "recovery; recover or cancel it on the robot, then resume the driver"
                        )
                else:
                    print(f"no run on the screen; the {LEGS[leg]} run already ended", flush=True)
                ticketed = False
                save(robot_ip, **where, phase="reset")
                await reset(page)
                finished += 1
                if loop == "once" and finished == len(legs):
                    print(f"ran each protocol once on {robot_ip}; the driver stops", flush=True)
                    return
                leg, phase = (leg + 1) % len(legs), "launch"
        except Exception as exc:
            save(robot_ip, **{
                **(load_checkpoint(robot_ip) or {}),
                **where,
                "step": getattr(legs[leg], "step", None),
                "error": f"{type(exc).__name__}: {exc}"[:1000],
                "traceback": traceback.format_exc()[-3000:],
            })
            raise
