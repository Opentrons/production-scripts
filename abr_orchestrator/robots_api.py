"""Read-only cache of each robot's HTTP API on port 31950."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import shlex
import subprocess
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from abr_runner import runner
from abr_runner.runner import ROBOTS

logger = logging.getLogger("abr_orchestrator.robots_api")

_LIVE = {"running", "paused", "finishing", "awaiting-recovery"}
_IDLE = {"stopped", "idle", "cancelled", "canceled"}
_active = None


def _norm(status) -> str:
    return str(status or "").strip().lower().replace("_", "-")


def awaiting_recovery(run: dict) -> bool:
    return _norm(run.get("status")) == "awaiting-recovery"


def well_status(run: dict) -> str:
    status = _norm(run.get("status"))
    warnings = run.get("warnings") or []
    if status == "succeeded":
        if run.get("hasEverEnteredErrorRecovery") or warnings:
            return "recovered"
        return "completed"
    if status == "failed":
        return "error"
    if status in _LIVE:
        return "live"
    if status in _IDLE:
        return "idle"
    return "unknown"


def well(run: dict) -> dict:
    return {
        "id": run.get("id"),
        "protocolId": run.get("protocolId"),
        "protocolName": run.get("protocolName"),
        "robotStatus": run.get("status"),
        "status": well_status(run),
        "error_notch": awaiting_recovery(run),
        "createdAt": run.get("createdAt"),
        "startedAt": run.get("startedAt"),
        "completedAt": run.get("completedAt"),
        "errors": run.get("errors") or [],
        "hasEverEnteredErrorRecovery": bool(run.get("hasEverEnteredErrorRecovery")),
    }


def _protocol_name(payload) -> str | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get("data", payload)
    if not isinstance(data, dict):
        return None
    meta = data.get("metadata") or {}
    if isinstance(meta, dict):
        for key in ("protocolName", "protocol_name"):
            if meta.get(key):
                return str(meta[key])
    files = data.get("files") or []
    if files and isinstance(files[0], dict) and files[0].get("name"):
        return str(files[0]["name"]).rsplit(".", 1)[0]
    return None


_PAGE = 200
# ponytail: 20k commands covers the longest ABR soak; raise it if a run gets cut off.
_COMMAND_CAP = 20_000
_COMMANDS: dict[tuple[str, str], list[dict]] = {}


def _slim(command: dict, index: int) -> dict:
    error = command.get("error") or None
    return {
        "index": index,
        "id": command.get("id"),
        "commandType": command.get("commandType"),
        "status": command.get("status"),
        "intent": command.get("intent"),
        "params": command.get("params") or {},
        "error": {key: error.get(key) for key in ("errorType", "errorCode", "detail")} if error else None,
        "notes": command.get("notes") or [],
        "createdAt": command.get("createdAt"),
        "startedAt": command.get("startedAt"),
        "completedAt": command.get("completedAt"),
    }


def _ips(state_dir=None) -> list[str]:
    if state_dir is None:
        return list(ROBOTS.values())
    from abr_orchestrator.fleet import robot_ips

    return list(dict.fromkeys(robot_ips(state_dir).values()))


# ponytail: one SSH try per 10 minutes on a robot that refused, so a missing key can't stall the poll.
_SSH_BACKOFF_S = 600

# The robot-server keeps uploads at <persistence root>/<schema version>/protocols/<protocol id>/<name>.
# The root differs between software builds, so it is read from the robot-server's systemd environment.
_PERSISTENCE_ROOT = (
    "systemctl show opentrons-robot-server -p Environment | tr ' ' '\\n'"
    " | sed -n 's/^OT_ROBOT_SERVER_persistence_directory=//p' | tail -n 1"
)
_PROTOCOL_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_NOT_ON_DISK = 3


def read_protocol_file(ip: str, protocol_id: str, name: str) -> bytes:
    """One uploaded protocol file, over SSH. The robot's HTTP API does not serve protocol source."""
    if not _PROTOCOL_ID.fullmatch(protocol_id) or not name or "/" in name or name in (".", ".."):
        raise ValueError("bad protocol file")
    script = (
        f"root=$({_PERSISTENCE_ROOT}); "
        f'for d in $(find "${{root:-/data}}/" /data/ -maxdepth 6 -type d -name {protocol_id} 2>/dev/null); do '
        f'[ -f "$d"/{shlex.quote(name)} ] && exec cat "$d"/{shlex.quote(name)}; done; exit {_NOT_ON_DISK}'
    )
    done = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "StrictHostKeyChecking=no", f"root@{ip}", script],
        capture_output=True, timeout=30,
    )
    if done.returncode == _NOT_ON_DISK:
        raise LookupError(f"the robot no longer has {name}")
    if done.returncode != 0:
        reason = (done.stderr.decode(errors="replace").strip().splitlines() or ["no output"])[-1]
        raise OSError(f"SSH to the robot failed: {reason}")
    return done.stdout


def _date_added(created_at) -> str:
    """The ODD's Date Added for an upload, like 10/6/26, in this host's time zone (the lab's)."""
    when = datetime.fromisoformat(str(created_at).replace("Z", "+00:00")).astimezone()
    return f"{when.month}/{when.day}/{when.year % 100}"


async def protocol_list(ip: str, client) -> list[dict]:
    """Every protocol on the robot as the ODD lists it: name and Date Added, newest first."""
    response = await client.get(f"http://{ip}:31950/protocols", headers={"opentrons-version": "*"}, timeout=10)
    response.raise_for_status()
    return [
        {"protocol_id": p["id"], "name": _protocol_name({"data": p}), "date_added": _date_added(p["createdAt"])}
        for p in sorted(response.json()["data"], key=lambda p: p.get("createdAt") or "", reverse=True)
    ]


async def protocol_parameters(ip: str, launches, client) -> list[dict]:
    """Runtime parameters of each protocol a driver launches, from the robot's latest analysis.

    launches is [(leg, protocol name, date added)]. The upload with that name and Date Added wins,
    else the newest with that name. parameters is None when the robot has no such protocol.
    """
    headers = {"opentrons-version": "*"}

    async def get(path: str) -> dict:
        response = await client.get(f"http://{ip}:31950{path}", headers=headers, timeout=10)
        response.raise_for_status()
        return response.json()["data"]

    protocols = sorted(await get("/protocols"), key=lambda p: p.get("createdAt") or "")
    found = []
    for leg, name, date_added in launches:
        named = [p for p in protocols if _protocol_name({"data": p}) == name]
        protocol = next((p for p in reversed(named) if _date_added(p.get("createdAt")) == date_added), None)
        protocol = protocol or (named[-1] if named else None)
        parameters = None
        if protocol and protocol.get("analysisSummaries"):
            analysis = await get(f"/protocols/{protocol['id']}/analyses/{protocol['analysisSummaries'][-1]['id']}")
            parameters = analysis.get("runTimeParameters") or []
        found.append({"leg": leg, "protocol": name, "protocol_id": (protocol or {}).get("id"), "parameters": parameters})
    return found


ODD_CDP_PORT = 9223


async def odd_devtools(ip: str, client) -> dict:
    """The touchscreen app's CDP socket, and a Chrome DevTools link to it served by the robot's own CDP port."""
    origin = f"{ip}:{ODD_CDP_PORT}"
    response = await client.get(f"http://{origin}/json/list", timeout=3)
    response.raise_for_status()
    targets = [t for t in response.json() or [] if isinstance(t, dict)]
    target = (
        next((t for t in targets if "opentrons" in str(t.get("title") or "").lower()), None)
        or next((t for t in targets if t.get("type") == "page"), None)
        or next(iter(targets), None)
    )
    if target is None or not (target.get("webSocketDebuggerUrl") or target.get("id")):
        raise LookupError("the touchscreen lists no page to inspect")
    # The robot may name itself localhost in the socket URL, so the path is re-homed on its IP.
    path = urlparse(str(target.get("webSocketDebuggerUrl") or "")).path or f"/devtools/page/{target['id']}"
    page = str(target.get("url") or "")
    return {
        "url": f"http://{origin}/devtools/inspector.html?ws={origin}{path}",
        "ws": f"ws://{origin}{path}",
        "title": target.get("title") or None,
        "screen": page.split("#", 1)[1] if "#" in page else None,
    }


class RobotCache:
    def __init__(self, state_dir=None):
        """With state_dir, every finished robot run is written to protocol_outcomes, driver or not."""
        self._rows: dict[str, dict] = {}
        self._protocols: dict[str, str] = {}
        self._task: asyncio.Task | None = None
        self._state_dir = state_dir
        self._health: dict[str, dict] = {}
        self._recorded: dict[str, set[str]] = {}
        self._ssh_after: dict[str, float] = {}

    def get(self, ip: str):
        row = self._rows.get(ip)
        if row is None:
            return None
        return {**row, "runs": list(row.get("runs") or [])}

    def snapshot(self) -> dict:
        return {ip: {**row, "runs": list(row.get("runs") or [])} for ip, row in self._rows.items()}

    async def poll_once(self, ips, client) -> None:
        for ip in ips:
            row = self._rows.setdefault(
                ip,
                {"runs": [], "failures": 0, "reachable": False, "unreachable": False, "fetched_at": None},
            )
            try:
                response = await client.get(
                    f"http://{ip}:31950/runs?pageLength=12",
                    headers={"opentrons-version": "*"},
                    timeout=3,
                )
                if hasattr(response, "raise_for_status"):
                    response.raise_for_status()
                payload = response.json() if hasattr(response, "json") else response
                runs = list((payload or {}).get("data") or [])
                for run in runs:
                    protocol_id = run.get("protocolId")
                    if protocol_id and protocol_id not in self._protocols:
                        run["protocolName"] = await self._fetch_protocol(ip, protocol_id, client)
                    elif protocol_id:
                        run["protocolName"] = self._protocols.get(protocol_id) or None
                row["runs"] = [well(run) for run in runs]
                row["failures"] = 0
                row["reachable"] = True
                row["unreachable"] = False
                row["fetched_at"] = datetime.now(timezone.utc).isoformat()
                with contextlib.suppress(Exception):
                    health = await client.get(f"http://{ip}:31950/health", headers={"opentrons-version": "*"}, timeout=3)
                    if hasattr(health, "raise_for_status"):
                        health.raise_for_status()
                    health = health.json() if hasattr(health, "json") else health
                    row["software"] = health.get("api_version")
                    row["system_version"] = health.get("system_version")
                    self._health[ip] = health
            except Exception as exc:
                row["failures"] = int(row.get("failures") or 0) + 1
                if row["failures"] >= 2:
                    row["reachable"] = False
                    row["unreachable"] = True
                logger.info("robot %s poll failed (%s): %s", ip, row["failures"], type(exc).__name__)
                continue
            if self._state_dir is not None:
                try:
                    await self._track(ip, row["runs"], client)
                except Exception:
                    logger.exception("robot %s run stats failed", ip)

    async def _track(self, ip: str, runs: list[dict], client) -> None:
        """Sample memory while a run is live and write each finished run's stats once."""
        if ip not in self._recorded:
            self._recorded[ip] = await asyncio.to_thread(runner.recorded_stats, self._state_dir, ip)
        done = self._recorded[ip]
        live = next((run for run in runs if run["status"] == "live"), None)
        if live and time.monotonic() >= self._ssh_after.get(ip, 0):
            sample = await asyncio.to_thread(runner.robot_memory, ip)
            if sample:
                await asyncio.to_thread(runner.record_memory_sample, self._state_dir, ip, live["id"], sample)
            else:
                self._ssh_after[ip] = time.monotonic() + _SSH_BACKOFF_S
                logger.info("robot %s memory sample failed; retrying in %ss", ip, _SSH_BACKOFF_S)
        for run in runs:
            if run["id"] in done or run["status"] == "live" or not (run.get("startedAt") and run.get("completedAt")):
                continue
            count = None
            with contextlib.suppress(Exception):
                response = await client.get(
                    f"http://{ip}:31950/runs/{run['id']}/commands?pageLength=1",
                    headers={"opentrons-version": "*"},
                    timeout=3,
                )
                response.raise_for_status()
                count = int(response.json()["meta"]["totalLength"])
            outcome = "cancelled" if _norm(run.get("robotStatus")) == "stopped" else run["status"]
            await asyncio.to_thread(
                runner.record_run_stats, self._state_dir, ip, run, outcome,
                health=self._health.get(ip), command_count=count,
            )
            done.add(run["id"])

    async def _fetch_protocol(self, ip: str, protocol_id: str, client) -> str | None:
        try:
            response = await client.get(
                f"http://{ip}:31950/protocols/{protocol_id}",
                headers={"opentrons-version": "*"},
                timeout=3,
            )
            if hasattr(response, "raise_for_status"):
                response.raise_for_status()
            payload = response.json() if hasattr(response, "json") else response
        except Exception:
            return None
        name = _protocol_name(payload) or ""
        self._protocols[protocol_id] = name
        return name or None

    async def live(self, ip: str, client) -> dict:
        """One on-demand look at a robot: identity, latest run, and current step."""
        headers = {"opentrons-version": "*"}
        now = datetime.now(timezone.utc).isoformat()

        async def get(path: str) -> dict:
            response = await client.get(f"http://{ip}:31950{path}", headers=headers, timeout=3)
            response.raise_for_status()
            return response.json()

        health, runs = await asyncio.gather(get("/health"), get("/runs?pageLength=1"), return_exceptions=True)
        row = self._rows.setdefault(ip, {"runs": [], "failures": 0, "reachable": False, "unreachable": False, "fetched_at": None})
        if isinstance(health, BaseException):
            row.update(reachable=False, unreachable=True)
            return {"reachable": False, "fetched_at": now}
        row.update(reachable=True, unreachable=False, failures=0)
        out = {
            "reachable": True,
            "fetched_at": now,
            "name": health.get("name"),
            "model": health.get("robot_model"),
            "software": health.get("api_version"),
            "run": None,
        }
        latest = None if isinstance(runs, BaseException) else ((runs or {}).get("data") or [None])[-1]
        if not latest:
            return out
        protocol_id = latest.get("protocolId")
        if protocol_id and protocol_id not in self._protocols:
            latest["protocolName"] = await self._fetch_protocol(ip, protocol_id, client)
        elif protocol_id:
            latest["protocolName"] = self._protocols.get(protocol_id) or None
        run = {**well(latest), "current": bool(latest.get("current")), "step": None}
        if _norm(latest.get("status")) in _LIVE:
            with contextlib.suppress(Exception):
                commands = await get(f"/runs/{latest['id']}/commands?pageLength=1")
                command = ((commands.get("data") or [None])[-1]) or {}
                meta = commands.get("meta") or {}
                run["step"] = {
                    "index": int(meta.get("cursor") or 0) + 1,
                    "total": meta.get("totalLength"),
                    "command": command.get("commandType"),
                    "status": command.get("status"),
                }
        out["run"] = run
        return out

    async def run_detail(self, ip: str, run_id: str, client) -> dict:
        """The robot's full record of one run, its protocol metadata, and its command errors."""
        headers = {"opentrons-version": "*"}

        async def get(path: str) -> dict:
            response = await client.get(f"http://{ip}:31950{path}", headers=headers, timeout=5)
            response.raise_for_status()
            return response.json()

        try:
            run = (await get(f"/runs/{run_id}"))["data"]
        except Exception:
            cached = next((r for r in (self._rows.get(ip) or {}).get("runs") or [] if r.get("id") == run_id), None)
            if cached:
                cached = {**cached, "status": cached.get("robotStatus"), "well": cached.get("status")}
            return {"reachable": False, "run": cached, "protocol": None, "command_errors": []}
        protocol = None
        if run.get("protocolId"):
            with contextlib.suppress(Exception):
                data = (await get(f"/protocols/{run['protocolId']}"))["data"]
                protocol = {
                    "name": _protocol_name({"data": data}),
                    "metadata": data.get("metadata") or {},
                    "files": [f.get("name") for f in data.get("files") or [] if isinstance(f, dict)],
                    "robotType": data.get("robotType"),
                }
        run["protocolName"] = (protocol or {}).get("name")
        errors = []
        with contextlib.suppress(Exception):
            errors = (await get(f"/runs/{run_id}/commandErrors?pageLength=200")).get("data") or []
        return {"reachable": True, "run": {**run, "well": well_status(run)}, "protocol": protocol, "command_errors": errors}

    async def run_commands(self, ip: str, run_id: str, client) -> list[dict]:
        """Every command in the run, slimmed. Finished runs are cached since they never change."""
        key = (ip, run_id)
        if key in _COMMANDS:
            return _COMMANDS[key]
        headers = {"opentrons-version": "*"}
        out: list[dict] = []
        cursor = 0
        while cursor < _COMMAND_CAP:
            response = await client.get(
                f"http://{ip}:31950/runs/{run_id}/commands?cursor={cursor}&pageLength={_PAGE}",
                headers=headers,
                timeout=10,
            )
            response.raise_for_status()
            payload = response.json()
            page = payload.get("data") or []
            for command in page:
                out.append(_slim(command, len(out)))
            total = int((payload.get("meta") or {}).get("totalLength") or 0)
            cursor += len(page)
            if not page or cursor >= total:
                break
        run = await client.get(f"http://{ip}:31950/runs/{run_id}", headers=headers, timeout=5)
        with contextlib.suppress(Exception):
            if _norm(run.json()["data"].get("status")) not in _LIVE:
                if len(_COMMANDS) >= 16:
                    _COMMANDS.pop(next(iter(_COMMANDS)))
                _COMMANDS[key] = out
        return out

    async def protocol_file(self, ip: str, run_id: str, client) -> dict:
        """The main file of the protocol a run ran: protocol_id, protocol_name, file, and source bytes."""
        headers = {"opentrons-version": "*"}

        async def get(path: str, missing: str) -> dict:
            response = await client.get(f"http://{ip}:31950{path}", headers=headers, timeout=5)
            if getattr(response, "status_code", 200) == 404:
                raise LookupError(missing)
            response.raise_for_status()
            return response.json()["data"]

        run = await get(f"/runs/{run_id}", "the robot has no such run")
        protocol_id = run.get("protocolId")
        if not protocol_id:
            raise LookupError("this run has no protocol")
        data = await get(f"/protocols/{protocol_id}", "the robot no longer has this protocol")
        files = [f for f in data.get("files") or [] if isinstance(f, dict) and f.get("name")]
        main = next((f for f in files if f.get("role") == "main"), files[0] if files else None)
        if main is None:
            raise LookupError("the robot lists no file for this protocol")
        source = await asyncio.to_thread(read_protocol_file, ip, protocol_id, main["name"])
        return {
            "protocol_id": protocol_id,
            "protocol_name": _protocol_name({"data": data}),
            "file": main["name"],
            "source": source,
        }

    async def _loop(self, ips) -> None:
        import httpx2 as httpx

        async with httpx.AsyncClient() as client:
            while True:
                await self.poll_once(_ips(self._state_dir) if self._state_dir else ips, client)
                await asyncio.sleep(30)

    async def start(self) -> None:
        global _active
        _active = self
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._loop(_ips()))

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def active_snapshot() -> dict:
    cache = _active
    if cache is None:
        return {}
    return cache.snapshot()
