"""Fleet grouping, log tails, stdout markers, and summary files."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from abr_runner.runner import CATALOG, ROBOTS, get_run, list_scripts, query_runs

_DONE = {"succeeded", "failed", "timed_out", "cancelled", "crashed"}
_ADDED = "added_robots.json"
_REMOVED = "removed_robots.json"
# ponytail: newest 100 runs per driver. Enough for this lab's long soaks.
_RUN_LIMIT = 100
# ponytail: scan the first 8MB. Raise the cap if ticket keys show up later in huge logs.
_MARKER_CAP = 8 * 1024 * 1024
_TAIL_CAP = 1_000_000
_SUMMARY = re.compile(r"summary file:\s+(?:summaries/)?(.+?\.md)")
_TICKET = re.compile(r"RQA-\d+")
_LOGS = re.compile(r"Successfully collected .+?'s logs")
_ASSIGN = re.compile(
    r"""^(START_PROTOCOL|REVERSE_PROTOCOL)\s*=\s*(['"])(.*?)\2\s*$""",
    re.M,
)
_STAMP = re.compile(r"(\d{4}-\d{2}-\d{2})[ T](\d{2})-(\d{2})-(\d{2})")
_MARKERS: dict[tuple, dict] = {}


def _repo() -> Path:
    return Path(os.environ.get("ABR_REPO", Path(__file__).resolve().parents[1]))


def _ip_of(script: dict) -> str | None:
    tags = script.get("tags")
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except json.JSONDecodeError:
            tags = []
    for tag in tags or []:
        if str(tag).startswith("ip:"):
            return str(tag)[3:]
    return None


def _registry(state_dir: Path) -> sqlite3.Connection | None:
    path = Path(state_dir) / "registry.db"
    if not path.is_file():
        return None
    uri = "file:" + path.resolve().as_posix() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def _from_text(text: str) -> dict:
    summaries, seen_s = [], set()
    for match in _SUMMARY.finditer(text):
        name = match.group(1).replace("\\", "/").split("/")[-1].strip()
        if name and name not in seen_s:
            seen_s.add(name)
            summaries.append(name)
    tickets = list(dict.fromkeys(_TICKET.findall(text)))
    return {"summaries": summaries, "tickets": tickets, "logs_collected": len(_LOGS.findall(text))}


def _scan(path: Path) -> dict:
    summaries, tickets = [], []
    seen_s, seen_t, log_at = set(), set(), set()
    overlap = 1024
    offset = 0
    prev = ""
    with path.open("r", errors="replace") as handle:
        while offset < _MARKER_CAP:
            chunk = handle.read(64 * 1024)
            if not chunk:
                break
            text = prev + chunk
            base = offset - len(prev)
            for match in _SUMMARY.finditer(text):
                if base + match.start() < offset:
                    continue
                name = match.group(1).replace("\\", "/").split("/")[-1].strip()
                if name and name not in seen_s:
                    seen_s.add(name)
                    summaries.append(name)
            for match in _TICKET.finditer(text):
                if base + match.start() < offset:
                    continue
                key = match.group(0)
                if key not in seen_t:
                    seen_t.add(key)
                    tickets.append(key)
            for match in _LOGS.finditer(text):
                pos = base + match.start()
                if pos >= offset:
                    log_at.add(pos)
            offset += len(chunk)
            prev = chunk[-overlap:]
    return {"summaries": summaries, "tickets": tickets, "logs_collected": len(log_at)}


def parse_markers(source, run_id: str | None = None) -> dict:
    path = None
    if isinstance(source, Path):
        path = source
    elif isinstance(source, str) and os.path.isfile(source):
        path = Path(source)
    if path is None:
        return _from_text("" if source is None else str(source))
    if not path.is_file():
        return {"summaries": [], "tickets": [], "logs_collected": 0}
    size = path.stat().st_size
    key = (run_id or path.parent.name, size)
    cached = _MARKERS.get(key)
    if cached is not None:
        return cached
    found = _scan(path)
    if len(_MARKERS) > 256:
        _MARKERS.clear()
    _MARKERS[key] = found
    return found


def _tail(path: Path, lines: int) -> str:
    if not path.is_file():
        return ""
    size = path.stat().st_size
    with path.open("rb") as handle:
        if size > _TAIL_CAP:
            handle.seek(size - _TAIL_CAP)
        data = handle.read(_TAIL_CAP)
    text = data.decode("utf-8", "replace")
    if size > _TAIL_CAP:
        text = text.split("\n", 1)[-1]
    return "\n".join(text.splitlines()[-lines:])


def _newest(runs: list[dict], field: str) -> dict | None:
    if not runs:
        return None
    return max(runs, key=lambda run: run.get(field) or "")


def _brief(run: dict, with_finish: bool) -> dict:
    body = {
        "run_id": run["run_id"],
        "script_id": run["script_id"],
        "status": run["status"],
        "started_at": run.get("started_at"),
    }
    if with_finish:
        body["finished_at"] = run.get("finished_at")
        line = (run.get("error_excerpt") or "").splitlines()
        body["error_excerpt"] = line[0] if line else None
    return body


def _protocol_rows(protocol_runs, ip: str) -> tuple[list, bool]:
    if not protocol_runs:
        return [], False
    row = protocol_runs.get(ip)
    if row is None:
        return [], False
    if isinstance(row, list):
        return row, False
    if isinstance(row, dict):
        return list(row.get("runs") or []), bool(row.get("reachable"))
    return [], False


def added_robots(state_dir: Path) -> dict[str, dict]:
    path = Path(state_dir) / _ADDED
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(name): row for name, row in data.items() if isinstance(row, dict) and row.get("ip")}


def _removed(state_dir: Path) -> list[str]:
    try:
        data = json.loads((Path(state_dir) / _REMOVED).read_text())
    except (OSError, json.JSONDecodeError):
        return []
    return [str(name) for name in data] if isinstance(data, list) else []


def _write(state_dir: Path, name: str, data) -> None:
    path = Path(state_dir) / name
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data) + "\n")
    tmp.replace(path)


def robot_ips(state_dir: Path) -> dict[str, str]:
    """Built-in fleet, then robots added from the fleet page, minus removed ones. A built-in name wins."""
    found = dict(ROBOTS)
    for name, row in added_robots(state_dir).items():
        if name not in found:
            found[name] = str(row["ip"])
    for name in _removed(state_dir):
        found.pop(name, None)
    return found


def forget_robot(state_dir: Path, name: str) -> bool:
    """Take a robot off the fleet page. Adding its IP again brings it back."""
    if name not in robot_ips(state_dir):
        return False
    rows = added_robots(state_dir)
    if rows.pop(name, None) is not None:
        _write(state_dir, _ADDED, rows)
    if name in ROBOTS:
        _write(state_dir, _REMOVED, sorted({*_removed(state_dir), name}))
    return True


def parse_ip(raw) -> str:
    try:
        addr = ipaddress.ip_address(str(raw or "").strip())
    except ValueError:
        raise ValueError("enter an IP address") from None
    if not isinstance(addr, ipaddress.IPv4Address):
        raise ValueError("enter an IPv4 address")
    return str(addr)


def _usable_name(name: str) -> bool:
    return bool(name) and len(name) <= 64 and name not in {".", ".."} and not any(c in name for c in "/\\\n\r\t")


async def discover(ip: str, client) -> dict:
    """Name and the rest of the identity, from the robot's own /health."""
    try:
        response = await client.get(f"http://{ip}:31950/health", headers={"opentrons-version": "*"}, timeout=3)
        response.raise_for_status()
        health = response.json()
    except Exception as exc:
        raise LookupError("the robot did not answer on port 31950") from exc
    if not isinstance(health, dict):
        raise LookupError("the robot did not answer on port 31950")
    name = str(health.get("name") or "").strip()
    if not _usable_name(name):
        raise LookupError("the robot did not give a usable name")
    return {
        "name": name,
        "model": health.get("robot_model") or None,
        "software": health.get("api_version") or None,
        "system_version": health.get("system_version") or None,
        "serial": health.get("robot_serial") or None,
    }


def remember_robot(state_dir: Path, ip: str, info: dict) -> dict:
    """Keep a discovered robot. The same IP again is the one already on the fleet."""
    known = robot_ips(state_dir)
    current = next((name for name, known_ip in known.items() if known_ip == ip), None)
    if current:
        return {"robot": current, "ip": ip, "added": False}
    removed = _removed(state_dir)
    builtin = next((name for name in removed if ROBOTS.get(name) == ip), None)
    if builtin:
        _write(state_dir, _REMOVED, [name for name in removed if name != builtin])
        return {"robot": builtin, "ip": ip, "added": True}
    name = info["name"]
    if name in known:
        raise ValueError(f"{name} is already on the fleet at {known[name]}")
    rows = added_robots(state_dir)
    rows[name] = {
        "ip": ip,
        "model": info.get("model"),
        "software": info.get("software"),
        "system_version": info.get("system_version"),
        "serial": info.get("serial"),
    }
    _write(state_dir, _ADDED, rows)
    return {"robot": name, "ip": ip, "added": True}


def robot_of(script_id: str, ip: str | None) -> str | None:
    """The ROBOTS name a driver belongs to: same name first, then same IP."""
    if script_id in ROBOTS:
        return script_id
    return next((name for name, robot_ip in ROBOTS.items() if robot_ip == ip), None)


def _drivers_by_robot(state_dir: Path) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {name: [] for name in ROBOTS}
    pairs = list(CATALOG)
    try:
        pairs += [(script["script_id"], _ip_of(script)) for script in list_scripts(Path(state_dir)) if script["enabled"]]
    except Exception:
        pass
    for script_id, ip in pairs:
        name = robot_of(script_id, ip)
        if name and script_id not in grouped[name]:
            grouped[name].append(script_id)
    catalog_pos = {script_id: index for index, (script_id, _ip) in enumerate(CATALOG)}
    return {name: sorted(ids, key=lambda sid: catalog_pos.get(sid, 999)) for name, ids in grouped.items()}


def _driver_runs(state_dir: Path, drivers: list[str]) -> list[dict]:
    runs = []
    for script_id in drivers:
        try:
            runs.extend(query_runs(Path(state_dir), script_id=script_id, limit=_RUN_LIMIT)["runs"])
        except Exception:
            continue
    return runs


def _ts(value) -> datetime | None:
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _windows(driver_runs: list[dict]) -> list[tuple]:
    now = datetime.now(timezone.utc)
    return [
        (start, _ts(run.get("finished_at")) or now, run)
        for run in driver_runs
        if (start := _ts(run.get("started_at")))
    ]


def _driver_at(windows: list[tuple], created_at) -> dict | None:
    """The driver run whose start-to-finish window holds created_at."""
    created = _ts(created_at)
    return next((run for start, end, run in windows if created and start <= created <= end), None)


def driver_for(state_dir: Path, robot: str, created_at) -> dict | None:
    drivers = _drivers_by_robot(state_dir).get(robot) or []
    run = _driver_at(_windows(_driver_runs(state_dir, drivers)), created_at)
    return _brief(run, True) if run else None


def robot_runs_for(state_dir: Path, run_id: str, protocol_runs=None) -> dict:
    """The robot a driver run drove and the robot runs created while it was running, newest first."""
    run = get_run(Path(state_dir), run_id)
    robot = next((name for name, ids in _drivers_by_robot(state_dir).items() if run["script_id"] in ids), None)
    if robot is None:
        return {"robot": None, "ip": None, "runs": []}
    windows = _windows([run])
    rows = [row for row in _protocol_rows(protocol_runs, ROBOTS[robot])[0] if _driver_at(windows, row.get("createdAt"))]
    epoch = datetime.min.replace(tzinfo=timezone.utc)
    rows.sort(key=lambda row: _ts(row.get("createdAt")) or epoch, reverse=True)
    return {"robot": robot, "ip": ROBOTS[robot], "runs": rows}


def all_runs(state_dir: Path, protocol_runs=None) -> list[dict]:
    """Every run the robots report, plus driver runs that never reached a robot, newest first.

    A robot run is tagged with the driver run whose start-to-finish window holds its createdAt.
    """
    rows = []
    grouped = _drivers_by_robot(state_dir)
    for name, ip in robot_ips(state_dir).items():
        drivers = grouped.get(name) or []
        driver_runs = _driver_runs(state_dir, drivers)
        windows = _windows(driver_runs)
        matched = set()
        for run in _protocol_rows(protocol_runs, ip)[0]:
            driver = _driver_at(windows, run.get("createdAt"))
            if driver:
                matched.add(driver["run_id"])
            rows.append(
                {
                    "kind": "robot",
                    "id": run.get("id"),
                    "robot": name,
                    "protocol": run.get("protocolName"),
                    "status": run.get("status"),
                    "created_at": run.get("createdAt"),
                    "driver_run_id": driver["run_id"] if driver else None,
                    "driver": driver["script_id"] if driver else None,
                }
            )
        for run in driver_runs:
            if run["run_id"] in matched:
                continue
            rows.append(
                {
                    "kind": "driver",
                    "id": run["run_id"],
                    "robot": name,
                    "protocol": None,
                    "status": run["status"],
                    "created_at": run.get("started_at") or run.get("created_at"),
                    "driver_run_id": run["run_id"],
                    "driver": run["script_id"],
                }
            )
    epoch = datetime.min.replace(tzinfo=timezone.utc)
    rows.sort(key=lambda row: _ts(row["created_at"]) or epoch, reverse=True)
    return rows


def snapshot(state_dir: Path, protocol_runs=None) -> list[dict]:
    grouped = _drivers_by_robot(state_dir)
    try:
        custom = {s["script_id"]: s["display_name"] for s in list_scripts(Path(state_dir)) if s["script_id"].startswith("custom-")}
    except Exception:
        custom = {}
    start = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    now = datetime.now(timezone.utc).isoformat()
    robots = []
    for name, ip in robot_ips(state_dir).items():
        drivers = grouped.get(name) or []
        runs = _driver_runs(state_dir, drivers)
        running = [run for run in runs if run["status"] == "running"]
        queued = [run for run in runs if run["status"] == "queued"]
        active = _newest(running, "started_at") or _newest(queued, "created_at")
        finished = _newest([run for run in runs if run["status"] in _DONE], "finished_at")
        tickets, seen = [], set()
        for run in runs:
            created = run.get("created_at") or ""
            ended = run.get("finished_at") or now
            if ended < start or created > now:
                continue
            run_dir = run.get("run_dir")
            if not run_dir:
                continue
            path = Path(run_dir) / "stdout.log"
            if not path.is_file():
                continue
            for key in parse_markers(path, run_id=run["run_id"])["tickets"]:
                if key not in seen:
                    seen.add(key)
                    tickets.append(key)
        protocol, reachable = _protocol_rows(protocol_runs, ip)
        live = (protocol_runs or {}).get(ip)
        robots.append(
            {
                "robot": name,
                "ip": ip,
                "drivers": drivers,
                "driver_names": {d: custom[d] for d in drivers if custom.get(d)},
                "reachable": reachable,
                "software": live.get("software") if isinstance(live, dict) else None,
                "active_driver": _brief(active, False) if active else None,
                "last_finished": _brief(finished, True) if finished else None,
                "tickets_7d": sorted(tickets),
                "protocol_runs": protocol,
            }
        )
    return robots


def run_logs(state_dir: Path, run_id: str, kind: str, tail: int | None = None) -> dict:
    if kind not in {"stdout", "stderr"}:
        raise ValueError(kind)
    run = get_run(Path(state_dir), run_id)
    if tail is None:
        tail = 400 if kind == "stdout" else 200
    path = Path(run["run_dir"]) / f"{kind}.log" if run.get("run_dir") else Path()
    body = {"text": _tail(path, tail), "tail": tail}
    if kind == "stdout":
        markers = parse_markers(path, run_id=run_id) if path.is_file() else {
            "summaries": [],
            "tickets": [],
            "logs_collected": 0,
        }
        body.update(markers)
    return body


def run_events(state_dir: Path, run_id: str) -> list[dict]:
    get_run(Path(state_dir), run_id)
    con = _registry(Path(state_dir))
    if con is None:
        return []
    try:
        rows = con.execute(
            "SELECT id, ts, type, payload FROM run_events WHERE run_id=? ORDER BY id",
            (run_id,),
        ).fetchall()
    finally:
        con.close()
    out: list[dict] = []
    batch: list = []

    def flush() -> None:
        if not batch:
            return
        last = batch[-1]
        sample = last["payload"]
        if sample:
            try:
                sample = json.loads(sample)
            except json.JSONDecodeError:
                pass
        out.append(
            {
                "type": "heartbeat",
                "count": len(batch),
                "first": batch[0]["ts"],
                "last": last["ts"],
                "last_sample": sample,
            }
        )
        batch.clear()

    for row in rows:
        if row["type"] == "heartbeat":
            batch.append(row)
            continue
        flush()
        payload = row["payload"]
        if payload:
            try:
                payload = json.loads(payload)
            except json.JSONDecodeError:
                pass
        out.append({"id": row["id"], "ts": row["ts"], "type": row["type"], "payload": payload})
    flush()
    return out


def _protocol_index() -> dict[str, list[str]]:
    from agent.agent_runner import _safe_protocol_name

    root = _repo() / "protocol_runs"
    found: dict[str, list[str]] = {}
    if not root.is_dir():
        return found
    for path in sorted(root.glob("*.py")):
        names = []
        for _kind, _quote, value in _ASSIGN.findall(path.read_text(errors="replace")):
            names.append(_safe_protocol_name(value))
        found[path.stem] = names
    return found


def _when(path: Path) -> str:
    match = _STAMP.search(path.name)
    if match:
        day, hour, minute, second = match.groups()
        return f"{day}T{hour}:{minute}:{second}"
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()


def _match_script(filename: str, protocols: dict[str, list[str]]) -> str | None:
    stem = filename[:-3] if filename.endswith(".md") else filename
    best, best_len = None, -1
    for script, names in protocols.items():
        for name in names:
            if name and (stem == name or stem.startswith(name + " ")) and len(name) > best_len:
                best, best_len = script, len(name)
    return best


def list_summaries(state_dir: Path, robot: str | None = None, since: str | None = None) -> list[dict]:
    protocols = _protocol_index()
    allowed = None
    if robot:
        if robot in protocols:
            allowed = {robot}
        else:
            allowed = {script_id for script_id, ip in CATALOG if ip == robot or script_id == robot}
            try:
                for script in list_scripts(Path(state_dir)):
                    if _ip_of(script) == robot:
                        allowed.add(script["script_id"])
            except Exception:
                pass
    root = _repo() / "sandbox" / "summaries"
    if not root.is_dir():
        return []
    rows = []
    for path in root.glob("*.md"):
        when = _when(path)
        if since and when < since:
            continue
        script = _match_script(path.name, protocols)
        if allowed is not None and script not in allowed:
            continue
        rows.append({"name": path.name, "robot": script, "when": when})
    rows.sort(key=lambda row: (row["when"], row["name"]), reverse=True)
    return rows


def read_summary_file(name: str) -> str:
    if not name or "/" in name or "\\" in name or ".." in name:
        raise ValueError("bad summary name")
    root = (_repo() / "sandbox" / "summaries").resolve()
    path = (root / name).resolve()
    if path.parent != root or not path.is_file():
        raise ValueError("bad summary name")
    return path.read_text(errors="replace")
