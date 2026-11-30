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
    asyncio.run(_stats())
    asyncio.run(_odd_devtools())
    asyncio.run(_parameters())


class ParamsClient:
    # Two uploads named Forward; the driver's Date Added picks the older one.
    PROTOCOLS = [
        {"id": "f-new", "createdAt": "2026-10-07T17:00:00Z", "metadata": {"protocolName": "Forward"}, "analysisSummaries": [{"id": "a2"}]},
        {"id": "f-old", "createdAt": "2026-10-06T17:00:00Z", "metadata": {"protocolName": "Forward"}, "analysisSummaries": [{"id": "a0"}, {"id": "a1"}]},
    ]

    async def get(self, url, headers=None, timeout=None):
        if url.endswith("/protocols"):
            return Resp({"data": self.PROTOCOLS})
        assert url.endswith("/protocols/f-old/analyses/a1"), url
        return Resp({"data": {"runTimeParameters": [{"variableName": "n", "type": "int", "default": 8}]}})


async def _parameters():
    from abr_orchestrator.robots_api import protocol_parameters

    found = await protocol_parameters("ip", [("forward", "Forward", "10/6/26"), ("reverse", "Reverse", "10/6/26")], ParamsClient())
    assert found == [
        {"leg": "forward", "protocol": "Forward", "protocol_id": "f-old", "parameters": [{"variableName": "n", "type": "int", "default": 8}]},
        {"leg": "reverse", "protocol": "Reverse", "protocol_id": None, "parameters": None},
    ], found


class CdpClient:
    def __init__(self, targets):
        self.targets = targets
        self.urls = []

    async def get(self, url, headers=None, timeout=None):
        self.urls.append(url)
        return Resp(self.targets)


async def _odd_devtools():
    from abr_orchestrator.robots_api import odd_devtools

    client = CdpClient([
        {"id": "w", "type": "service_worker", "title": "sw", "url": "file:///sw.js"},
        {"id": "p1", "type": "page", "title": "Opentrons", "url": "file:///opt/app/index.html#/dashboard",
         "webSocketDebuggerUrl": "ws://127.0.0.1:9223/devtools/page/p1"},
    ])
    found = await odd_devtools("10.14.19.66", client)
    assert client.urls == ["http://10.14.19.66:9223/json/list"]
    assert found == {
        "url": "http://10.14.19.66:9223/devtools/inspector.html?ws=10.14.19.66:9223/devtools/page/p1",
        "ws": "ws://10.14.19.66:9223/devtools/page/p1",
        "title": "Opentrons",
        "screen": "/dashboard",
    }
    bare = await odd_devtools("10.0.0.9", CdpClient([{"id": "only", "type": "page", "url": "about:blank"}]))
    assert bare["url"].endswith("?ws=10.0.0.9:9223/devtools/page/only") and bare["screen"] is None
    try:
        await odd_devtools("10.0.0.9", CdpClient([]))
    except LookupError:
        pass
    else:
        raise AssertionError("no CDP target is a LookupError")


class StatsClient:
    def __init__(self):
        self.status = "running"
        self.command_gets = 0

    async def get(self, url, headers=None, timeout=None):
        if url.endswith("/health"):
            return Resp({"api_version": "10.1.0", "robot_serial": "FLXA1"})
        if "/protocols/" in url:
            return Resp({"data": {"metadata": {"protocolName": "Hand Started"}}})
        if "/commands?" in url:
            self.command_gets += 1
            return Resp({"data": [], "meta": {"totalLength": 321}})
        done = self.status == "succeeded"
        return Resp({"data": [
            {"id": "hand", "status": self.status, "protocolId": "p-hand", "errors": [],
             "createdAt": "2026-10-06T12:00:00Z", "startedAt": "2026-10-06T12:01:00Z",
             "completedAt": "2026-10-06T12:31:00Z" if done else None},
            {"id": "never-started", "status": "stopped", "protocolId": "p-hand",
             "createdAt": "2026-10-05T12:00:00Z", "startedAt": None, "completedAt": "2026-10-05T12:01:00Z"},
        ]})


async def _stats():
    import tempfile

    import abr_runner
    from abr_runner import runner

    samples = iter([{"mem_total_kb": 4096000, "mem_available_kb": 3072000, "server_rss_kb": 102400}, {}])
    real = runner.robot_memory
    runner.robot_memory = lambda ip: next(samples)
    try:
        with tempfile.TemporaryDirectory() as raw:
            state = Path(raw)
            abr_runner.init(state)
            ip = "10.14.19.66"
            client = StatsClient()
            cache = RobotCache(state)
            await cache.poll_once([ip], client)
            assert abr_runner.query_outcomes(state, robot_ip=ip) == []
            await cache.poll_once([ip], client)
            assert cache._ssh_after[ip] > 0, "a failed SSH sample backs off"
            client.status = "succeeded"
            await cache.poll_once([ip], client)
            await cache.poll_once([ip], client)
            rows = abr_runner.query_outcomes(state, robot_ip=ip)
            assert [row["robot_run_id"] for row in rows] == ["hand"]
            row = rows[0]
            assert row["source"] == "detected" and row["outcome"] == "completed" and row["robot_name"] == "abr4"
            assert row["protocol_name"] == "Hand Started" and row["robot_serial"] == "FLXA1"
            assert row["duration_s"] == 1800 and row["setup_s"] == 60 and row["command_count"] == 321
            assert row["mem_samples"] == 1 and row["mem_used_peak_mb"] == 1000 and row["server_rss_peak_mb"] == 100
            assert client.command_gets == 1, "a recorded run is not fetched again"
            assert RobotCache(state)._recorded == {}
            fresh = RobotCache(state)
            await fresh.poll_once([ip], client)
            assert client.command_gets == 1, "a restart reads recorded runs from the registry"
    finally:
        runner.robot_memory = real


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

    await _protocol_file(cache)


class GoneClient(RunClient):
    async def get(self, url, headers=None, timeout=None):
        if "/protocols/" in url:
            response = Resp({})
            response.status_code = 404
            return response
        return await super().get(url, headers, timeout)


async def _protocol_file(cache):
    from abr_orchestrator import robots_api

    reads = []
    real = robots_api.read_protocol_file
    robots_api.read_protocol_file = lambda ip, protocol_id, name: reads.append((ip, protocol_id, name)) or b"print(1)\n"
    try:
        found = await cache.protocol_file("10.0.0.9", "r9", RunClient())
        assert found == {"protocol_id": "p1", "protocol_name": "Olink Target", "file": "olink.py", "source": b"print(1)\n"}
        assert reads == [("10.0.0.9", "p1", "olink.py")]
        try:
            await cache.protocol_file("10.0.0.9", "r9", GoneClient())
        except LookupError as exc:
            assert "no longer has this protocol" in str(exc)
        else:
            raise AssertionError("a deleted protocol is a LookupError")
    finally:
        robots_api.read_protocol_file = real
    for protocol_id, name in (("p1", "a.py"), ("2996d27a-0b6d-4111-a344-9dc10244511a", "../x.py"), ("2996d27a-0b6d-4111-a344-9dc10244511a; rm", "a.py")):
        try:
            robots_api.read_protocol_file("10.0.0.9", protocol_id, name)
        except ValueError:
            continue
        raise AssertionError(f"{protocol_id!r} {name!r} must not reach SSH")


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
