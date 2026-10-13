"""The forward/reverse loop every driver runs. utils.checkpoint records where it is."""

import traceback

from agent import agent_runner
from utils.checkpoint import LEGS, load_checkpoint, resume_point, save
from utils.page import connect, on_run_screen, reset, wait_for_run_outcome
from utils.shift import Shift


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
