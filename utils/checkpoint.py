"""Where a driver's forward/reverse loop is, saved so a stopped driver can resume.

Each leg (forward, then reverse) moves through phases: launch -> run -> report -> reset.
<state>/drivers/<robot ip>.json names the leg and phase in progress, the launch step, and
the error that stopped the driver. start="resume" picks up from it:

- launch:   back to the protocol list and launch the same protocol again
- run:      the protocol may still be on the robot; wait for its outcome without resetting
- recovery: the run paused in error recovery and was ticketed; wait for it to end, without a second ticket
- report, reset: the outcome was handled; return to the dashboard and launch the other protocol
"""

import json
import os
from datetime import datetime, timezone

from abr_runner.runner import _state

LEGS = ("forward", "reverse")
STARTS = ("forward", "reverse", "resume", "next")


def checkpoint_path(robot_ip):
    return _state() / "drivers" / f"{robot_ip}.json"


def load_checkpoint(robot_ip) -> dict | None:
    try:
        return json.loads(checkpoint_path(robot_ip).read_text())
    except (OSError, ValueError):
        return None


def save(robot_ip, /, **fields) -> None:
    path = checkpoint_path(robot_ip)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields.update(
        robot_ip=robot_ip,
        at=datetime.now(timezone.utc).isoformat(),
        registry_run=os.environ.get("ABR_RUN_ID"),
    )
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(fields, indent=2))
    tmp.replace(path)


def resume_point(checkpoint, start) -> tuple[int, str]:
    """(leg index, first phase) for start = forward, reverse, resume, or None (forward)."""
    if start in LEGS:
        return LEGS.index(start), "launch"
    if start != "resume" or not checkpoint or checkpoint.get("leg") not in LEGS:
        return 0, "launch"
    leg = LEGS.index(checkpoint["leg"])
    if checkpoint.get("phase") in ("launch", "run"):
        return leg, checkpoint["phase"]
    if checkpoint.get("phase") == "recovery":
        return leg, "run"
    return 1 - leg, "launch"


def describe_resume(checkpoint) -> str:
    leg, phase = resume_point(checkpoint, "resume")
    if (checkpoint or {}).get("phase") == "recovery":
        return (
            f"wait for the {LEGS[leg]} run paused in error recovery to end (recovered or canceled on the "
            "robot) without filing it again, then continue the loop"
        )
    if phase == "run":
        return f"wait for the {LEGS[leg]} protocol already on the robot, then continue the loop"
    return f"return to the dashboard, then launch the {LEGS[leg]} protocol"
