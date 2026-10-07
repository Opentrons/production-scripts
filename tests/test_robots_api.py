"""python tests/test_robots_api.py"""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from abr_orchestrator.robots_api import RobotCache, awaiting_recovery, well_status

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "robot_runs" / "runs.json"
EXPECTED = {
    "completed-run": "completed",
    "recovered-run": "recovered",
    "warnings-run": "recovered",
    "failed-run": "error",
    "running-run": "live",
    "paused-run": "live",
    "finishing-run": "live",
    "recovery-run": "live",
    "stopped-run": "idle",
    "idle-run": "idle",
    "other-run": "unknown",
}


class Resp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


class Client:
    def __init__(self, fail=False):
        self.fail = fail
        self.protocol_gets = 0
        self.runs_gets = 0
        self.timeouts = []
        self.headers = []

    async def get(self, url, headers=None, timeout=None):
        self.timeouts.append(timeout)
        self.headers.append(headers)
        if self.fail:
            raise OSError("robot down")
        if "/protocols/" in url:
            self.protocol_gets += 1
            return Resp({"data": {"id": "p-olink", "metadata": {"protocolName": "Olink Target"}}})
        self.runs_gets += 1
        assert "pageLength=12" in url
        return Resp(json.loads(FIXTURE.read_text()))


def main():
    payload = json.loads(FIXTURE.read_text())
    by_id = {run["id"]: run for run in payload["data"]}
    assert set(by_id) == set(EXPECTED)
    for run_id, status in EXPECTED.items():
        assert well_status(by_id[run_id]) == status
    assert awaiting_recovery(by_id["recovery-run"]) is True
    assert awaiting_recovery(by_id["failed-run"]) is False

    asyncio.run(_poll())


async def _poll():
    client = Client()
    cache = RobotCache()
    await cache.poll_once(["10.14.19.114"], client)
    await cache.poll_once(["10.14.19.114"], client)
    assert client.protocol_gets == 1
    assert client.runs_gets == 2
    assert client.timeouts == [3, 3, 3]
    assert client.headers[0]["opentrons-version"] == "*"
    row = cache.get("10.14.19.114")
    assert row["reachable"] is True
    assert row["failures"] == 0
    wells = {run["id"]: run for run in row["runs"]}
    assert wells["completed-run"]["status"] == "completed"
    assert wells["completed-run"]["protocolName"] == "Olink Target"
    assert wells["recovery-run"]["status"] == "live"
    assert wells["recovery-run"]["error_notch"] is True
    assert wells["failed-run"]["error_notch"] is False

    down = Client(fail=True)
    lonely = RobotCache()
    await lonely.poll_once(["10.0.0.8"], down)
    once = lonely.get("10.0.0.8")
    assert once["failures"] == 1
    assert once["unreachable"] is False
    await lonely.poll_once(["10.0.0.8"], down)
    twice = lonely.get("10.0.0.8")
    assert twice["failures"] == 2
    assert twice["unreachable"] is True
    assert twice["reachable"] is False

    await cache.poll_once(["10.14.19.114"], down)
    still = cache.get("10.14.19.114")
    assert still["reachable"] is True
    assert still["runs"]
    await cache.poll_once(["10.14.19.114"], down)
    gone = cache.get("10.14.19.114")
    assert gone["reachable"] is False
    assert gone["unreachable"] is True
    assert gone["runs"]


if __name__ == "__main__":
    main()
