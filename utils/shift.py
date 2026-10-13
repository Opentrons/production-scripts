"""A driver shift: 24/7 loops forever, 12/7 stops before a protocol that would end past 12 hours."""

import asyncio
import statistics
from datetime import datetime
from time import monotonic

import requests

from abr_orchestrator.robots_api import _protocol_name

MODES = {"24/7": None, "12/7": 12}


def _ts(value):
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def past_durations(robot_ip, protocol_name) -> list[float]:
    """Seconds from start to finish of each run of protocol_name the robot completed."""
    headers = {"opentrons-version": "*"}
    base = f"http://{robot_ip}:31950"
    protocols = requests.get(f"{base}/protocols", headers=headers, timeout=10).json().get("data") or []
    ids = {p["id"] for p in protocols if _protocol_name({"data": p}) == protocol_name}
    runs = requests.get(f"{base}/runs", headers=headers, timeout=10).json().get("data") or []
    return [
        (_ts(run["completedAt"]) - _ts(run["startedAt"])).total_seconds()
        for run in runs
        if run.get("protocolId") in ids and run.get("status") == "succeeded" and run.get("startedAt") and run.get("completedAt")
    ]


class Shift:
    def __init__(self, robot_ip, hours=None):
        self.robot_ip = robot_ip
        self.deadline = None if hours is None else monotonic() + hours * 3600

    async def fits(self, protocol_name) -> bool:
        """Whether protocol_name should finish inside the shift, by the median of its past runs.

        A protocol with no history (or an unreachable robot) runs if any time is left.
        """
        if self.deadline is None:
            return True
        left = self.deadline - monotonic()
        try:
            past = await asyncio.to_thread(past_durations, self.robot_ip, protocol_name)
        except Exception as exc:
            print(f"no run history from {self.robot_ip} ({exc}); assuming {protocol_name!r} fits", flush=True)
            past = []
        need = statistics.median(past) if past else 0
        print(f"{protocol_name!r} takes ~{need / 3600:.1f}h; {left / 3600:.1f}h left in the shift", flush=True)
        return left > 0 and need <= left
