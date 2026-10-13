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
        if url.endswith("/health"):
            return Resp({"api_version": "10.1.0-alpha.6", "system_version": "v10.1.0-alpha.6"})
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
    asyncio.run(_detail())


class RunClient:
    def __init__(self, total=450, status="failed"):
        self.total = total
        self.status = status
        self.pages = 0

    async def get(self, url, headers=None, timeout=None):
        if "/commandErrors" in url:
            return Resp({"data": [{"id": "e1", "errorType": "tipPhysicallyMissing", "detail": "no tip"}]})
        if "/commands?" in url:
            self.pages += 1
            cursor = int(url.split("cursor=")[1].split("&")[0])
            page = [
                {"id": f"c{i}", "commandType": "aspirate", "status": "failed" if i == self.total - 1 else "succeeded",
                 "params": {"volume": 10}, "error": {"errorType": "x", "detail": "boom", "wrappedErrors": []} if i == self.total - 1 else None}
                for i in range(cursor, min(cursor + 200, self.total))
            ]
            return Resp({"data": page, "meta": {"totalLength": self.total}})
        if "/protocols/" in url:
            return Resp({"data": {"metadata": {"protocolName": "Olink Target"}, "files": [{"name": "olink.py"}]}})
        return Resp({"data": {"id": "r9", "status": self.status, "protocolId": "p1", "errors": []}})


async def _detail():
    cache = RobotCache()
    detail = await cache.run_detail("10.0.0.9", "r9", RunClient())
    assert detail["reachable"] is True
    assert detail["run"]["well"] == "error"
    assert detail["protocol"]["name"] == "Olink Target"
    assert detail["command_errors"][0]["errorType"] == "tipPhysicallyMissing"

    client = RunClient()
    commands = await cache.run_commands("10.0.0.9", "r9", client)
    assert [cmd["index"] for cmd in commands] == list(range(450))
    assert client.pages == 3
    assert commands[-1]["error"] == {"errorType": "x", "errorCode": None, "detail": "boom"}
    assert await cache.run_commands("10.0.0.9", "r9", client) is commands
    assert client.pages == 3

    live = RunClient(total=5, status="running")
    await cache.run_commands("10.0.0.9", "live", live)
    await cache.run_commands("10.0.0.9", "live", live)
    assert live.pages == 2

    down = await cache.run_detail("10.0.0.9", "r9", Client(fail=True))
    assert down == {"reachable": False, "run": None, "protocol": None, "command_errors": []}


async def _poll():
    client = Client()
    cache = RobotCache()
    await cache.poll_once(["10.14.19.114"], client)
    await cache.poll_once(["10.14.19.114"], client)
    assert client.protocol_gets == 1
    assert client.runs_gets == 2
    assert client.timeouts == [3, 3, 3, 3, 3]
    assert client.headers[0]["opentrons-version"] == "*"
    row = cache.get("10.14.19.114")
    assert row["reachable"] is True
    assert row["software"] == "10.1.0-alpha.6"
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
