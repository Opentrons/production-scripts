"""One supervised process per robot driver. No LLM.

The driver already loops forever, so a run is that process, not one protocol.
schedules restart a driver on an interval; cron lives in abr_runner.automations.
Cancel stops the local process group only and leaves the robot alone.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ponytail: uuid7 is the stdlib sortable id. No ulid, croniter, or pyyaml.
_SCHEMA = '{"type":"object","additionalProperties":false}'
_SOAK_S = 7 * 24 * 3600
_DRIVER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "mode": {"enum": ["24/7", "12/7"], "default": "24/7"},
        "start": {"enum": ["forward", "reverse", "resume", "next"]},
        # Not positional: the driver reads these from its environment.
        "rtp": {"type": "object", "env": "ABR_RTP"},
        "release": {"type": "string", "env": "ABR_RELEASE"},
    },
}
# The lab's robots.
ROBOTS = {
    "abr1": "10.14.19.116",
    "abr2": "10.14.19.173",
    "Ultima": "10.14.19.159",
    "abr4": "10.14.19.66",
    "abr5": "10.14.19.67",
    "abr6": "10.14.19.114",
    "abr7": "10.14.19.71",
    "abr8": "10.14.19.70",
    "abr9": "10.14.19.68",
    "abr10": "10.14.19.73",
    "abr11": "10.14.19.74",
    "abr12": "10.14.19.69",
    "abr13": "10.14.19.72",
    "abr14": "10.14.19.111",
}
# Driver scripts and the IP each targets (ROBOT_IP in protocol_runs/<id>.py).
CATALOG = [
    ("abr1", "10.14.19.116"),
    ("abr2", "10.14.19.173"),
    ("abr4", "10.14.19.66"),
    ("abr5", "10.14.19.67"),
    ("abr6", "10.14.19.114"),
    ("abr7", "10.14.19.71"),
    ("abr9", "10.14.19.68"),
    ("abr10", "10.14.19.73"),
    ("abr14", "10.14.19.111"),
    ("dvt10", "10.14.19.113"),
]
_UUID = re.compile(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b")
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?")
_HEX = re.compile(r"0x[0-9a-fA-F]+")
_QS = re.compile(r"\?[^ \n]*")
_NUM = re.compile(r"\d+")
hook_caller = None  # tests set this; production uses _default_hook
_MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def error_signature(text: str) -> str:
    folded = _NUM.sub("", _QS.sub("", _HEX.sub("", _ISO.sub("", _UUID.sub("", text)))))
    folded = re.sub(r"\s+", " ", folded).strip().lower()
    return hashlib.sha1(folded.encode()).hexdigest()


def _uuid7() -> uuid.UUID:
    # uuid.uuid7 is Python 3.14+; the Pi runs 3.13. Same layout: 48-bit ms timestamp, then random.
    if hasattr(uuid, "uuid7"):
        return uuid.uuid7()
    # UUID(version=7) is rejected before 3.14, so set the version/variant bits by hand.
    rand = int.from_bytes(os.urandom(10), "big")
    rand_a, rand_b = rand >> 68, rand & ((1 << 62) - 1)  # 12 + 62 random bits
    n = (time.time_ns() // 1_000_000) << 80 | 7 << 76 | rand_a << 64 | 0b10 << 62 | rand_b
    return uuid.UUID(int=n)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cfg() -> dict:
    def num(name, default, cast=float):
        raw = os.environ.get(name)
        return default if raw is None or raw == "" else cast(raw)

    return {
        "max_concurrent": num("ABR_MAX_CONCURRENT", 16, int),
        "hooks": os.environ.get("ABR_HOOKS", "0") == "1",
        "retention_days": num("ABR_RETENTION_DAYS", 14, int),
        "heartbeat_s": num("ABR_HEARTBEAT_S", 30),
        "min_free_mb": num("ABR_MIN_FREE_MB", 200, int),
        "max_disk_pct": num("ABR_MAX_DISK_PCT", 90),
        "term_wait_s": num("ABR_TERM_WAIT_S", 15),
        "poll_s": num("ABR_POLL_S", 0.5),
    }


def _repo() -> Path:
    raw = os.environ.get("ABR_REPO", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parents[1]


def _ip(tags) -> str | None:
    for tag in json.loads(tags or "[]"):
        if str(tag).startswith("ip:"):
            return str(tag)[3:]
    return None


def _con(state_dir: Path) -> sqlite3.Connection:
    state_dir.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(state_dir / "registry.db", timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def _event(con, run_id: str, kind: str, payload: dict | None = None) -> None:
    con.execute(
        "INSERT INTO run_events (run_id, ts, type, payload) VALUES (?,?,?,?)",
        (run_id, _now(), kind, json.dumps(payload) if payload else None),
    )


def _migration_files() -> list[tuple[int, Path]]:
    found = []
    for path in _MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql"):
        found.append((int(path.name[:3]), path))
    found.sort()
    return found


def _schema_versions(con: sqlite3.Connection) -> set[int]:
    try:
        return {int(row["version"]) for row in con.execute("SELECT version FROM schema_version")}
    except sqlite3.OperationalError:
        return set()


def init(state_dir: Path) -> None:
    con = _con(state_dir)
    try:
        for version, path in _migration_files():
            if version in _schema_versions(con):
                continue
            con.executescript(path.read_text())
            if version not in _schema_versions(con):
                con.execute("INSERT INTO schema_version (version) VALUES (?)", (version,))
    finally:
        con.close()
    repo = str(_repo())
    for script_id, ip in CATALOG:
        upsert_script(
            state_dir,
            script_id,
            ["{python}", "main.py", script_id],
            timeout_s=_SOAK_S,
            tags=[f"ip:{ip}"],
            workdir=repo,
            params_schema=_DRIVER_SCHEMA,
            display_name=script_id,
        )


def upsert_script(
    state_dir: Path,
    script_id: str,
    argv: list,
    *,
    timeout_s: int = 30,
    tags: list | None = None,
    workdir: str | None = None,
    params_schema: dict | None = None,
    display_name: str | None = None,
) -> None:
    con = _con(state_dir)
    try:
        con.execute(
            """
            INSERT INTO scripts (
                script_id, display_name, command, workdir, params_schema, timeout_s, tags
            ) VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(script_id) DO UPDATE SET
                display_name=excluded.display_name,
                command=excluded.command,
                workdir=excluded.workdir,
                params_schema=excluded.params_schema,
                timeout_s=excluded.timeout_s,
                tags=excluded.tags
            """,
            (
                script_id,
                display_name or script_id,
                json.dumps(argv),
                workdir or str(_repo()),
                json.dumps(params_schema or json.loads(_SCHEMA)),
                timeout_s,
                json.dumps(tags or []),
            ),
        )
    finally:
        con.close()


def _row(row) -> dict:
    return {key: row[key] for key in row.keys()}


def _script(con, script_id: str):
    row = con.execute("SELECT * FROM scripts WHERE script_id=?", (script_id,)).fetchone()
    if row is None or not row["enabled"]:
        raise ValueError(f"unknown script {script_id}")
    return row


def _check_params(schema_text: str, params: dict) -> None:
    schema = json.loads(schema_text)
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    props = schema.get("properties") or {}
    if schema.get("additionalProperties") is False and set(params) - set(props):
        raise ValueError(f"unknown params: {sorted(set(params) - set(props))}")
    missing = [key for key in schema.get("required") or [] if key not in params]
    if missing:
        raise ValueError(f"missing params: {missing}")
    for key, value in params.items():
        allowed = (props.get(key) or {}).get("enum")
        if allowed and value not in allowed:
            raise ValueError(f"{key} must be one of {allowed}")


def list_scripts(state_dir: Path) -> list[dict]:
    con = _con(state_dir)
    try:
        return [_row(row) for row in con.execute("SELECT * FROM scripts ORDER BY script_id")]
    finally:
        con.close()


def get_run(state_dir: Path, run_id: str) -> dict:
    con = _con(state_dir)
    try:
        row = con.execute(
            """
            SELECT runs.*, scripts.command, scripts.workdir, scripts.timeout_s,
                   scripts.tags, scripts.params_schema
            FROM runs JOIN scripts ON scripts.script_id = runs.script_id
            WHERE run_id=?
            """,
            (run_id,),
        ).fetchone()
    finally:
        con.close()
    if row is None:
        raise ValueError(run_id)
    return _row(row)


def query_runs(
    state_dir: Path,
    script_id: str | None = None,
    status: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = 20,
    cursor: str | None = None,
) -> dict:
    clauses, args = [], []
    for column, value in (
        ("script_id", script_id),
        ("status", status),
    ):
        if value:
            clauses.append(f"{column}=?")
            args.append(value)
    if since:
        clauses.append("created_at>=?")
        args.append(since)
    if until:
        clauses.append("created_at<?")
        args.append(until)
    if cursor:
        created, _, rid = cursor.partition("|")
        clauses.append("(created_at<? OR (created_at=? AND run_id<?))")
        args.extend((created, created, rid))
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    con = _con(state_dir)
    try:
        rows = [
            _row(row)
            for row in con.execute(
                f"SELECT * FROM runs{where} ORDER BY created_at DESC, run_id DESC LIMIT ?",
                (*args, limit),
            )
        ]
    finally:
        con.close()
    next_cursor = None
    if len(rows) == limit:
        last = rows[-1]
        next_cursor = f"{last['created_at']}|{last['run_id']}"
    return {"runs": rows, "cursor": next_cursor}


def get_metrics(state_dir: Path, run_ids: list[str]) -> dict:
    found = {run_id: {} for run_id in run_ids}
    if not run_ids:
        return found
    con = _con(state_dir)
    try:
        marks = ",".join("?" for _ in run_ids)
        for row in con.execute(
            f"SELECT run_id, name, value FROM run_metrics WHERE run_id IN ({marks})",
            run_ids,
        ):
            found.setdefault(row["run_id"], {})[row["name"]] = row["value"]
    finally:
        con.close()
    return found


def metric_trend(state_dir: Path, script_id: str, metric: str, since: str, bucket: str = "day") -> list[dict]:
    # ponytail: day buckets only. Hour buckets when a caller asks for them.
    del bucket
    con = _con(state_dir)
    try:
        rows = con.execute(
            """
            SELECT substr(runs.finished_at, 1, 10) AS bucket, AVG(run_metrics.value) AS value
            FROM run_metrics JOIN runs ON runs.run_id = run_metrics.run_id
            WHERE runs.script_id=? AND run_metrics.name=? AND runs.finished_at>=?
            GROUP BY bucket ORDER BY bucket
            """,
            (script_id, metric, since),
        ).fetchall()
    finally:
        con.close()
    return [{"bucket": row["bucket"], "value": row["value"]} for row in rows]


def find_by_error_signature(state_dir: Path, sig: str, limit: int = 20) -> list[dict]:
    con = _con(state_dir)
    try:
        return [
            _row(row)
            for row in con.execute(
                "SELECT * FROM runs WHERE error_signature=? ORDER BY created_at DESC LIMIT ?",
                (sig, limit),
            )
        ]
    finally:
        con.close()


def record_outcome(
    state_dir: Path,
    robot_ip: str,
    outcome: str,
    *,
    protocol_name: str | None = None,
    leg: str | None = None,
    driver_run_id: str | None = None,
    health: dict | None = None,
    robot_run: dict | None = None,
) -> None:
    """One finished protocol on a robot, with the software the robot reported at that moment."""
    health, robot_run = health or {}, robot_run or {}
    con = _con(state_dir)
    try:
        con.execute(
            """
            INSERT INTO protocol_outcomes (
                driver_run_id, robot_ip, robot_run_id, protocol_name, leg, outcome, robot_status,
                api_version, system_version, robot_serial, started_at, completed_at, recorded_at, source
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'driver')
            ON CONFLICT(robot_ip, robot_run_id) DO UPDATE SET
                driver_run_id=COALESCE(excluded.driver_run_id, driver_run_id),
                protocol_name=COALESCE(excluded.protocol_name, protocol_name),
                leg=COALESCE(excluded.leg, leg),
                outcome=excluded.outcome,
                robot_status=excluded.robot_status,
                completed_at=excluded.completed_at,
                recorded_at=excluded.recorded_at,
                source='driver'
            """,
            (
                driver_run_id,
                robot_ip,
                robot_run.get("id"),
                protocol_name,
                leg,
                outcome,
                robot_run.get("status"),
                health.get("api_version"),
                health.get("system_version"),
                health.get("robot_serial"),
                robot_run.get("startedAt"),
                robot_run.get("completedAt"),
                _now(),
            ),
        )
    finally:
        con.close()


_MEM_KEYS = {"MemTotal": "mem_total_kb", "MemAvailable": "mem_available_kb", "VmRSS": "server_rss_kb"}
_MEM_CMD = (
    "grep -E '^(MemTotal|MemAvailable):' /proc/meminfo; "
    "p=$(systemctl show -p MainPID --value opentrons-robot-server); "
    "grep '^VmRSS:' /proc/$p/status"
)


def robot_memory(robot_ip: str) -> dict:
    """The robot's MemTotal, MemAvailable and robot-server VmRSS in kB, over SSH. Empty when SSH fails."""
    try:
        out = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "StrictHostKeyChecking=no",
             f"root@{robot_ip}", _MEM_CMD],
            capture_output=True, text=True, timeout=15,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    found = {}
    for line in out.splitlines():
        name, _, rest = line.partition(":")
        if name in _MEM_KEYS and rest.split() and rest.split()[0].isdigit():
            found[_MEM_KEYS[name]] = int(rest.split()[0])
    return found


def record_memory_sample(state_dir: Path, robot_ip: str, robot_run_id: str, sample: dict) -> None:
    if not sample:
        return
    con = _con(state_dir)
    try:
        con.execute(
            """
            INSERT INTO robot_memory_samples (robot_ip, robot_run_id, ts, mem_total_kb, mem_available_kb, server_rss_kb)
            VALUES (?,?,?,?,?,?)
            """,
            (robot_ip, robot_run_id, _now(), sample.get("mem_total_kb"), sample.get("mem_available_kb"),
             sample.get("server_rss_kb")),
        )
    finally:
        con.close()


def _seconds(start, end) -> float | None:
    if not (start and end):
        return None
    try:
        began = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        ended = datetime.fromisoformat(str(end).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (ended - began).total_seconds()


def _mb(kb) -> float | None:
    return None if kb is None else round(kb / 1024, 1)


def robot_name(robot_ip: str) -> str | None:
    return next((name for name, ip in [*ROBOTS.items(), *CATALOG] if ip == robot_ip), None)


def recorded_stats(state_dir: Path, robot_ip: str) -> set[str]:
    """Robot run ids on this robot that already have timing stats."""
    con = _con(state_dir)
    try:
        return {
            row["robot_run_id"]
            for row in con.execute(
                "SELECT robot_run_id FROM protocol_outcomes WHERE robot_ip=? AND duration_s IS NOT NULL",
                (robot_ip,),
            )
        }
    finally:
        con.close()


def record_run_stats(
    state_dir: Path,
    robot_ip: str,
    run: dict,
    outcome: str,
    *,
    health: dict | None = None,
    command_count: int | None = None,
) -> None:
    """Timing, counts and robot memory for one finished robot run, whoever started it.

    run is the robot's /runs record (or robots_api.well of it). A driver's leg, outcome and
    protocol name win over the poller's when both record the same run.
    """
    health = health or {}
    run_id = run.get("id")
    if not run_id:
        return
    con = _con(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        where = (robot_ip, run_id)
        agg = con.execute(
            """
            SELECT COUNT(*) AS n, MAX(mem_total_kb) AS total,
                   MAX(mem_total_kb - mem_available_kb) AS used_peak, MAX(server_rss_kb) AS rss_peak
            FROM robot_memory_samples WHERE robot_ip=? AND robot_run_id=?
            """,
            where,
        ).fetchone()
        ends = [
            con.execute(
                f"""
                SELECT mem_total_kb - mem_available_kb AS used, server_rss_kb AS rss
                FROM robot_memory_samples WHERE robot_ip=? AND robot_run_id=? ORDER BY ts {order}, id {order} LIMIT 1
                """,
                where,
            ).fetchone()
            for order in ("ASC", "DESC")
        ]
        first, last = (row or {"used": None, "rss": None} for row in ends)
        started, completed, created = run.get("startedAt"), run.get("completedAt"), run.get("createdAt")
        con.execute(
            """
            INSERT INTO protocol_outcomes (
                robot_ip, robot_run_id, protocol_name, outcome, robot_status, api_version, system_version,
                robot_serial, started_at, completed_at, recorded_at, source, robot_name, protocol_id,
                created_at, setup_s, duration_s, command_count, error_count, error_recovery, mem_samples,
                mem_total_mb, mem_used_start_mb, mem_used_peak_mb, mem_used_end_mb,
                server_rss_start_mb, server_rss_peak_mb, server_rss_end_mb
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,'detected',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(robot_ip, robot_run_id) DO UPDATE SET
                protocol_name=COALESCE(protocol_name, excluded.protocol_name),
                outcome=CASE WHEN source='driver' THEN outcome ELSE excluded.outcome END,
                robot_status=excluded.robot_status,
                api_version=COALESCE(api_version, excluded.api_version),
                system_version=COALESCE(system_version, excluded.system_version),
                robot_serial=COALESCE(robot_serial, excluded.robot_serial),
                started_at=excluded.started_at,
                completed_at=excluded.completed_at,
                source=COALESCE(source, 'detected'),
                robot_name=excluded.robot_name,
                protocol_id=excluded.protocol_id,
                created_at=excluded.created_at,
                setup_s=excluded.setup_s,
                duration_s=excluded.duration_s,
                command_count=COALESCE(excluded.command_count, command_count),
                error_count=excluded.error_count,
                error_recovery=excluded.error_recovery,
                mem_samples=excluded.mem_samples,
                mem_total_mb=excluded.mem_total_mb,
                mem_used_start_mb=excluded.mem_used_start_mb,
                mem_used_peak_mb=excluded.mem_used_peak_mb,
                mem_used_end_mb=excluded.mem_used_end_mb,
                server_rss_start_mb=excluded.server_rss_start_mb,
                server_rss_peak_mb=excluded.server_rss_peak_mb,
                server_rss_end_mb=excluded.server_rss_end_mb
            """,
            (
                robot_ip,
                run_id,
                run.get("protocolName"),
                outcome,
                run.get("robotStatus", run.get("status")),
                health.get("api_version"),
                health.get("system_version"),
                health.get("robot_serial"),
                started,
                completed,
                _now(),
                robot_name(robot_ip) or health.get("name"),
                run.get("protocolId"),
                created,
                _seconds(created, started),
                _seconds(started, completed),
                command_count,
                len(run.get("errors") or []),
                int(bool(run.get("hasEverEnteredErrorRecovery"))),
                agg["n"],
                _mb(agg["total"]),
                _mb(first["used"]),
                _mb(agg["used_peak"]),
                _mb(last["used"]),
                _mb(first["rss"]),
                _mb(agg["rss_peak"]),
                _mb(last["rss"]),
            ),
        )
        cutoff = (datetime.now(timezone.utc) - timedelta(days=_cfg()["retention_days"])).isoformat()
        con.execute("DELETE FROM robot_memory_samples WHERE ts<?", (cutoff,))
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


_PRE = {"a": "alpha", "b": "beta"}


def _version_parts(text: str | None) -> tuple[list[int], list[str]]:
    tokens = [_PRE.get(tok, tok) for tok in re.findall(r"\d+|[a-z]+", (text or "").lower())]
    if tokens[:1] == ["v"]:
        tokens = tokens[1:]
    cut = next((i for i, tok in enumerate(tokens) if not tok.isdigit()), len(tokens))
    release = [int(tok) for tok in tokens[:cut]]
    while release and release[-1] == 0:
        release.pop()
    return release, tokens[cut:]


def version_matches(query: str, version: str | None) -> bool:
    """"10.1 alpha 6" matches 10.1.0-alpha.6 and 10.1.0a6. "10.1" matches every 10.1 build."""
    q_rel, q_pre = _version_parts(query)
    v_rel, v_pre = _version_parts(version)
    if not (q_rel or q_pre) or not version:
        return False
    if q_pre:
        return q_rel == v_rel and v_pre[: len(q_pre)] == q_pre
    return v_rel[: len(q_rel)] == q_rel


def version_key(text: str | None) -> tuple:
    """Sorts versions: 10.1.0-alpha.6 < 10.1.0 < 10.1.1."""
    release, pre = _version_parts(text)
    return release, not pre, [int(tok) if tok.isdigit() else tok for tok in pre]


def query_outcomes(
    state_dir: Path,
    robot_ip: str | None = None,
    software: str | None = None,
    since: str | None = None,
    limit: int = 50,
) -> list[dict]:
    clauses, args = [], []
    if robot_ip:
        clauses.append("robot_ip=?")
        args.append(robot_ip)
    if since:
        clauses.append("recorded_at>=?")
        args.append(since)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    con = _con(state_dir)
    try:
        rows = con.execute(f"SELECT * FROM protocol_outcomes{where} ORDER BY recorded_at DESC, id DESC", args)
        found = []
        for row in rows:
            if software and not (
                version_matches(software, row["api_version"]) or version_matches(software, row["system_version"])
            ):
                continue
            found.append(_row(row))
            if len(found) >= limit:
                break
        return found
    finally:
        con.close()


def outcome_versions(state_dir: Path, robot_ip: str | None = None) -> list[dict]:
    con = _con(state_dir)
    try:
        return [
            _row(row)
            for row in con.execute(
                """
                SELECT robot_ip, api_version, COUNT(*) AS outcomes, MAX(recorded_at) AS last_seen
                FROM protocol_outcomes WHERE ?1 IS NULL OR robot_ip=?1
                GROUP BY robot_ip, api_version ORDER BY last_seen DESC
                """,
                (robot_ip,),
            )
        ]
    finally:
        con.close()


def list_schedules(state_dir: Path) -> list[dict]:
    con = _con(state_dir)
    try:
        return [_row(row) for row in con.execute("SELECT * FROM schedules ORDER BY schedule_id")]
    finally:
        con.close()


def enqueue(
    state_dir: Path,
    script_id: str,
    params: dict | None = None,
    requested_by: str = "",
    reason: str = "",
    priority: int = 100,
    schedule_id: str | None = None,
) -> str:
    params = params or {}
    con = _con(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        script = _script(con, script_id)
        _check_params(script["params_schema"], params)
        if schedule_id:
            existing = con.execute(
                "SELECT run_id FROM runs WHERE schedule_id=? AND status='queued'",
                (schedule_id,),
            ).fetchone()
            if existing:
                con.commit()
                return existing["run_id"]
        run_id = str(_uuid7())
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        run_dir = str(state_dir / "runs" / day / run_id)
        con.execute(
            """
            INSERT INTO runs (
                run_id, script_id, params, status, priority, requested_by,
                request_reason, schedule_id, created_at, run_dir
            ) VALUES (?,?,?,'queued',?,?,?,?,?,?)
            """,
            (
                run_id,
                script_id,
                json.dumps(params),
                priority,
                requested_by or getpass.getuser(),
                reason,
                schedule_id,
                _now(),
                run_dir,
            ),
        )
        _event(con, run_id, "enqueued", {"by": requested_by, "schedule_id": schedule_id})
        con.commit()
        return run_id
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def request_cancel(state_dir: Path, run_id: str, requested_by: str = "") -> None:
    con = _con(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT status, schedule_id FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise ValueError(run_id)
        if row["status"] == "queued":
            con.execute(
                "UPDATE runs SET status='cancelled', finished_at=?, cancel_requested=1 WHERE run_id=?",
                (_now(), run_id),
            )
            _event(con, run_id, "finished", {"status": "cancelled", "by": requested_by})
        elif row["status"] == "running":
            con.execute("UPDATE runs SET cancel_requested=1 WHERE run_id=?", (run_id,))
            _event(con, run_id, "cancel_requested", {"by": requested_by})
        # A cancelled soak must not be started again by the scheduler.
        if row["schedule_id"] and row["status"] in ("queued", "running"):
            con.execute("UPDATE schedules SET enabled=0 WHERE schedule_id=?", (row["schedule_id"],))
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _resource_reason(state_dir: Path) -> str | None:
    cfg = _cfg()
    usage = shutil.disk_usage(state_dir)
    if (100 * usage.used / usage.total) > cfg["max_disk_pct"]:
        return "disk"
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        avail = None
        for line in meminfo.read_text().splitlines():
            if line.startswith("MemAvailable:"):
                avail = int(line.split()[1]) / 1024
        if avail is not None and avail < cfg["min_free_mb"]:
            return "memory"
    cap = os.environ.get("ABR_TEMP_MAX_C")
    if cap:
        try:
            out = subprocess.check_output(["vcgencmd", "measure_temp"], text=True, timeout=2)
            temp = float(out.split("=", 1)[1].split("'")[0])
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            temp = None
        if temp is not None and temp > float(cap):
            return "temp"
    return None


def claim(state_dir: Path) -> dict | None:
    reason = _resource_reason(state_dir)
    con = _con(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        if reason:
            waiting = con.execute(
                "SELECT run_id FROM runs WHERE status='queued' ORDER BY priority, created_at LIMIT 1"
            ).fetchone()
            if waiting:
                _event(con, waiting["run_id"], "resource_wait", {"reason": reason})
            con.commit()
            return None
        running = con.execute(
            """
            SELECT runs.script_id, scripts.tags FROM runs
            JOIN scripts ON scripts.script_id = runs.script_id
            WHERE runs.status='running'
            """
        ).fetchall()
        if len(running) >= _cfg()["max_concurrent"]:
            con.commit()
            return None
        busy_scripts = {row["script_id"] for row in running}
        busy_ips = {ip for row in running if (ip := _ip(row["tags"]))}
        queued = con.execute(
            """
            SELECT runs.run_id, runs.script_id, scripts.tags FROM runs
            JOIN scripts ON scripts.script_id = runs.script_id
            WHERE runs.status='queued'
            ORDER BY runs.priority, runs.created_at
            """
        ).fetchall()
        chosen = None
        for row in queued:
            ip = _ip(row["tags"])
            if row["script_id"] in busy_scripts or (ip and ip in busy_ips):
                continue
            chosen = row["run_id"]
            break
        if chosen is None:
            con.commit()
            return None
        updated = con.execute(
            """
            UPDATE runs SET status='running', started_at=?, pid=NULL
            WHERE run_id=? AND status='queued'
            RETURNING run_id
            """,
            (_now(), chosen),
        ).fetchone()
        if updated is None:
            con.commit()
            return None
        _event(con, chosen, "started", None)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return None if updated is None else get_run(state_dir, chosen)


def _signal_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return


def _killpg(proc: subprocess.Popen, wait_s: float) -> int:
    # proc.wait reaps the zombie. os.kill(pid, 0) still succeeds on one.
    _signal_group(proc.pid)
    try:
        return proc.wait(timeout=wait_s)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        return proc.wait()


def _argv(run: dict) -> list[str]:
    argv = [sys.executable if part == "{python}" else part for part in json.loads(run["command"])]
    props = json.loads(run["params_schema"]).get("properties") or {}
    params = json.loads(run["params"] or "{}")
    # Params are positional, so a missing earlier param takes its default.
    for key, spec in props.items():
        if "env" in spec:
            continue
        value = params.get(key, spec.get("default"))
        if value is None:
            break
        argv.append(str(value))
    return argv


def _sample(pid: int) -> dict:
    info = {"pid": pid}
    status = Path(f"/proc/{pid}/status")
    if status.exists():
        for line in status.read_text().splitlines():
            if line.startswith("VmRSS:"):
                info["rss_kb"] = int(line.split()[1])
    return info


def _finish(state_dir: Path, run_id: str, status: str, exit_code, excerpt: str, sig: str | None, logs: list[str]) -> None:
    con = _con(state_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute(
            """
            UPDATE runs
            SET status=?, finished_at=?, exit_code=?, error_excerpt=?, error_signature=?, log_paths=?
            WHERE run_id=? AND status='running'
            """,
            (status, _now(), exit_code, (excerpt or "")[-2048:], sig, json.dumps(logs), run_id),
        )
        if cur.rowcount:
            _event(con, run_id, "finished", {"status": status, "exit_code": exit_code})
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def extract_metrics(run_dir: Path) -> dict:
    path = run_dir / "run_log.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}
    metrics = {
        "command_count": float(len(data.get("commands") or [])),
        "error_count": float(len(data.get("errors") or [])),
    }
    if data.get("hasEverEnteredErrorRecovery"):
        metrics["error_recovery"] = 1.0
    duration = _seconds(data.get("startedAt"), data.get("completedAt"))
    if duration is not None:
        metrics["duration_s"] = duration
    return metrics


def _save_metrics(state_dir: Path, run_id: str, metrics: dict) -> None:
    if not metrics:
        return
    con = _con(state_dir)
    try:
        for name, value in metrics.items():
            con.execute(
                """
                INSERT INTO run_metrics (run_id, name, value) VALUES (?,?,?)
                ON CONFLICT(run_id, name) DO UPDATE SET value=excluded.value
                """,
                (run_id, name, float(value)),
            )
    finally:
        con.close()


def fire_hooks(state_dir: Path, run_id: str) -> None:
    if not _cfg()["hooks"]:
        return
    run = get_run(state_dir, run_id)
    _one_hook(state_dir, run, "summary")
    errors = get_metrics(state_dir, [run_id]).get(run_id, {}).get("error_count", 0)
    if run["status"] in ("failed", "timed_out", "crashed") or errors:
        _one_hook(state_dir, run, "error_jira")


def _one_hook(state_dir: Path, run: dict, agent: str) -> None:
    # ponytail: one attempt. A retry can file a second Jira.
    con = _con(state_dir)
    try:
        prior = con.execute(
            "SELECT id FROM agent_invocations WHERE run_id=? AND agent=?",
            (run["run_id"], agent),
        ).fetchone()
        if prior:
            return
        con.execute(
            """
            INSERT INTO agent_invocations (run_id, agent, trigger, status, started_at)
            VALUES (?,?,?,?,?)
            """,
            (run["run_id"], agent, "post_run_hook", "started", _now()),
        )
        invocation = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    finally:
        con.close()
    status, ref = "succeeded", None
    try:
        caller = hook_caller or _default_hook
        ref = caller(agent, run)
    except Exception as exc:
        status, ref = "failed", str(exc)[:500]
        traceback.print_exc()
    con = _con(state_dir)
    try:
        con.execute(
            "UPDATE agent_invocations SET status=?, finished_at=?, output_ref=? WHERE id=?",
            (status, _now(), ref, invocation),
        )
    finally:
        con.close()


def _default_hook(agent: str, run: dict):
    # Existing agents key off the robot IP and the robot's latest run.
    # Leave ABR_HOOKS=0 until the drivers stop calling them too.
    from abr_orchestrator import adapters

    ip = _ip(run["tags"]) or ""
    previous = os.environ.get("ABR_AGENT_TRIGGER")
    os.environ["ABR_AGENT_TRIGGER"] = "post_run_hook"
    try:
        if agent == "summary":
            adapters.run_summary_sync(ip, trigger="post_run_hook")
            return "summary"
        adapters.run_jira_sync(ip, trigger="post_run_hook")
        return "jira"
    finally:
        if previous is None:
            os.environ.pop("ABR_AGENT_TRIGGER", None)
        else:
            os.environ["ABR_AGENT_TRIGGER"] = previous


def execute(state_dir: Path, run_id: str) -> dict:
    run = get_run(state_dir, run_id)
    if run["status"] != "running":
        raise RuntimeError(f"{run_id} is {run['status']}")
    if run["cancel_requested"]:
        _finish(state_dir, run_id, "cancelled", None, "", None, [])
        fire_hooks(state_dir, run_id)
        return get_run(state_dir, run_id)
    run_dir = Path(run["run_dir"])
    run_dir.mkdir(parents=True, exist_ok=True)
    out_path, err_path = run_dir / "stdout.log", run_dir / "stderr.log"
    env = os.environ.copy()
    env["ABR_RUN_ID"] = run_id
    env["ABR_RUN_DIR"] = str(run_dir)
    env["ABR_STATE_DIR"] = str(state_dir)
    env.setdefault("ABR_REPO", str(_repo()))
    workdir = str(Path(run["workdir"]).resolve()) if run.get("workdir") else str(_repo())
    py_path = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    if workdir not in py_path:
        env["PYTHONPATH"] = os.pathsep.join([workdir, *py_path])
    params = json.loads(run["params"] or "{}")
    for key, spec in (json.loads(run["params_schema"]).get("properties") or {}).items():
        if "env" in spec and key in params:
            value = params[key]
            env[spec["env"]] = value if isinstance(value, str) else json.dumps(value)
    out_f = open(out_path, "wb")
    err_f = open(err_path, "wb")
    cfg = _cfg()
    status, code = "failed", None
    try:
        proc = subprocess.Popen(
            _argv(run),
            cwd=run["workdir"],
            env=env,
            stdout=out_f,
            stderr=err_f,
            start_new_session=True,
        )
    except OSError as exc:
        out_f.close()
        err_f.close()
        _finish(state_dir, run_id, "crashed", None, str(exc), error_signature(str(exc)), [])
        fire_hooks(state_dir, run_id)
        return get_run(state_dir, run_id)
    con = _con(state_dir)
    try:
        con.execute("UPDATE runs SET pid=? WHERE run_id=?", (proc.pid, run_id))
    finally:
        con.close()
    deadline = time.monotonic() + (run["timeout_s"] or 0)
    last_hb = time.monotonic()
    try:
        while True:
            code = proc.poll()
            if code is not None:
                status = "succeeded" if code == 0 else "failed"
                break
            if run["timeout_s"] and time.monotonic() >= deadline:
                code = _killpg(proc, cfg["term_wait_s"])
                status = "timed_out"
                break
            current = get_run(state_dir, run_id)
            if current["cancel_requested"]:
                code = _killpg(proc, cfg["term_wait_s"])
                status = "cancelled"
                break
            if time.monotonic() - last_hb >= cfg["heartbeat_s"]:
                con = _con(state_dir)
                try:
                    _event(con, run_id, "heartbeat", _sample(proc.pid))
                finally:
                    con.close()
                last_hb = time.monotonic()
            time.sleep(cfg["poll_s"])
    except Exception:
        if proc.poll() is None:
            code = _killpg(proc, cfg["term_wait_s"])
        status = "crashed"
    finally:
        if proc.poll() is None:
            _killpg(proc, cfg["term_wait_s"])
        out_f.close()
        err_f.close()
    stderr = err_path.read_text(errors="replace") if err_path.exists() else ""
    sig = None
    if status in ("failed", "timed_out", "crashed"):
        sig = error_signature(stderr.strip() or status)
    logs = [str(out_path), str(err_path)]
    _finish(state_dir, run_id, status, code, stderr, sig, logs)
    metrics = {}
    try:
        metrics = extract_metrics(run_dir)
        _save_metrics(state_dir, run_id, metrics)
        if metrics:
            (run_dir / "metrics.json").write_text(json.dumps(metrics))
    except Exception:
        traceback.print_exc()
    snap = get_run(state_dir, run_id)
    snap["metrics"] = metrics
    (run_dir / "run.json").write_text(json.dumps(snap, indent=2, default=str))
    fire_hooks(state_dir, run_id)
    return get_run(state_dir, run_id)


def recover(state_dir: Path) -> list[str]:
    con = _con(state_dir)
    try:
        rows = con.execute("SELECT run_id, pid FROM runs WHERE status='running'").fetchall()
    finally:
        con.close()
    crashed = []
    for row in rows:
        pid = row["pid"]
        alive = False
        if pid:
            try:
                os.kill(pid, 0)
                alive = True
            except ProcessLookupError:
                alive = False
            except PermissionError:
                alive = True
            except OSError:
                alive = False
        if alive:
            continue
        _finish(state_dir, row["run_id"], "crashed", None, "runner restarted", error_signature("runner restarted"), [])
        con = _con(state_dir)
        try:
            _event(con, row["run_id"], "recovered", {"pid": pid})
        finally:
            con.close()
        fire_hooks(state_dir, row["run_id"])
        crashed.append(row["run_id"])
    _fail_dead_invocations(state_dir)
    return crashed


def _fail_dead_invocations(state_dir: Path) -> None:
    """Mark started agent rows failed when their pid is gone. Ignore a schema that lacks them."""
    try:
        con = _con(state_dir)
    except sqlite3.Error:
        return
    try:
        try:
            rows = list(
                con.execute(
                    "SELECT id, pid FROM agent_invocations WHERE status='started' AND pid IS NOT NULL"
                )
            )
        except sqlite3.Error:
            return
        now = _now()
        for row in rows:
            pid = row["pid"]
            if not isinstance(pid, int) or pid <= 0:
                continue
            try:
                os.kill(pid, 0)
            except PermissionError:
                continue
            except OSError:
                pass
            else:
                continue
            try:
                con.execute(
                    "UPDATE agent_invocations SET status='failed', finished_at=?, output_ref=? "
                    "WHERE id=? AND status='started'",
                    (now, "process ended", row["id"]),
                )
            except sqlite3.Error:
                return
    finally:
        con.close()


def add_schedule(state_dir: Path, script_id: str, interval_s: int) -> str:
    con = _con(state_dir)
    try:
        _script(con, script_id)
        schedule_id = str(_uuid7())
        con.execute(
            "INSERT INTO schedules (schedule_id, script_id, interval_s, enabled) VALUES (?,?,?,1)",
            (schedule_id, script_id, interval_s),
        )
        return schedule_id
    finally:
        con.close()


def set_schedule(state_dir: Path, schedule_id: str, enabled: bool) -> None:
    con = _con(state_dir)
    try:
        cur = con.execute(
            "UPDATE schedules SET enabled=?, last_enqueued_at=NULL WHERE schedule_id=?",
            (1 if enabled else 0, schedule_id),
        )
        if not cur.rowcount:
            raise ValueError(schedule_id)
    finally:
        con.close()


def tick(state_dir: Path) -> int:
    con = _con(state_dir)
    try:
        schedules = con.execute(
            "SELECT * FROM schedules WHERE enabled=1 AND interval_s IS NOT NULL"
        ).fetchall()
    finally:
        con.close()
    added = 0
    for schedule in schedules:
        con = _con(state_dir)
        try:
            active = con.execute(
                "SELECT run_id FROM runs WHERE schedule_id=? AND status IN ('queued','running')",
                (schedule["schedule_id"],),
            ).fetchone()
            last = con.execute(
                """
                SELECT finished_at FROM runs
                WHERE schedule_id=? AND finished_at IS NOT NULL
                ORDER BY finished_at DESC LIMIT 1
                """,
                (schedule["schedule_id"],),
            ).fetchone()
        finally:
            con.close()
        if active:
            continue
        if last:
            finished = datetime.fromisoformat(last["finished_at"])
            if datetime.now(timezone.utc) - finished < timedelta(seconds=schedule["interval_s"]):
                continue
        enqueue(
            state_dir,
            schedule["script_id"],
            requested_by="scheduler",
            reason="schedule",
            schedule_id=schedule["schedule_id"],
        )
        con = _con(state_dir)
        try:
            con.execute(
                "UPDATE schedules SET last_enqueued_at=? WHERE schedule_id=?",
                (_now(), schedule["schedule_id"]),
            )
        finally:
            con.close()
        added += 1
    from abr_runner import automations

    return added + automations.tick(state_dir)


def cleanup(state_dir: Path) -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=_cfg()["retention_days"])).isoformat()
    con = _con(state_dir)
    try:
        old = con.execute(
            """
            SELECT run_dir FROM runs
            WHERE status='succeeded' AND finished_at IS NOT NULL AND finished_at<?
            ORDER BY finished_at
            """,
            (cutoff,),
        ).fetchall()
    finally:
        con.close()
    removed = 0
    for row in old:
        path = Path(row["run_dir"] or "")
        if path.is_dir():
            shutil.rmtree(path)
            removed += 1
    usage = shutil.disk_usage(state_dir)
    if (100 * usage.used / usage.total) <= _cfg()["max_disk_pct"]:
        return removed
    con = _con(state_dir)
    try:
        extra = con.execute(
            """
            SELECT run_dir FROM runs WHERE status='succeeded' AND run_dir IS NOT NULL
            ORDER BY finished_at
            """
        ).fetchall()
    finally:
        con.close()
    for row in extra:
        path = Path(row["run_dir"])
        if not path.is_dir():
            continue
        shutil.rmtree(path)
        removed += 1
        usage = shutil.disk_usage(state_dir)
        if (100 * usage.used / usage.total) <= _cfg()["max_disk_pct"]:
            break
    return removed


def _exec_safe(state_dir: Path, run_id: str) -> None:
    try:
        execute(state_dir, run_id)
    except Exception:
        traceback.print_exc()
        try:
            if get_run(state_dir, run_id)["status"] == "running":
                _finish(state_dir, run_id, "crashed", None, traceback.format_exc()[-500:], error_signature("execute failed"), [])
                fire_hooks(state_dir, run_id)
        except Exception:
            traceback.print_exc()


def serve(state_dir: Path, stop: threading.Event | None = None, poll_s: float | None = None) -> None:
    init(state_dir)
    recover(state_dir)
    stop = stop or threading.Event()
    wait = _cfg()["poll_s"] if poll_s is None else poll_s
    workers: list[threading.Thread] = []
    while not stop.is_set():
        try:
            tick(state_dir)
            cleanup(state_dir)
            while not stop.is_set():
                run = claim(state_dir)
                if not run:
                    break
                thread = threading.Thread(target=_exec_safe, args=(state_dir, run["run_id"]), daemon=False)
                thread.start()
                workers.append(thread)
        except Exception:
            traceback.print_exc()
        stop.wait(wait)
    # Drivers are their own session, so stopping this process does not stop them.
    grace = _cfg()["term_wait_s"]
    deadline = time.monotonic() + grace
    for thread in workers:
        thread.join(timeout=max(0.0, deadline - time.monotonic()))
    con = _con(state_dir)
    try:
        stuck = con.execute("SELECT pid FROM runs WHERE status='running' AND pid IS NOT NULL").fetchall()
    finally:
        con.close()
    for row in stuck:
        _signal_group(row["pid"])
        try:
            os.killpg(row["pid"], signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    for thread in workers:
        thread.join(timeout=2)


def _state() -> Path:
    raw = os.environ.get("ABR_STATE_DIR", "").strip()
    return Path(raw) if raw else Path.home() / ".local/share/abr"


def _since(text: str | None) -> str | None:
    if not text:
        return None
    now = datetime.now(timezone.utc)
    if text.endswith("h"):
        return (now - timedelta(hours=float(text[:-1]))).isoformat()
    if text.endswith("d"):
        return (now - timedelta(days=float(text[:-1]))).isoformat()
    return text


def _show(run: dict) -> None:
    print(f"{run['run_id']}  {run['status']}  {run['script_id']}")


def _load_env() -> None:
    from dotenv import load_dotenv

    load_dotenv(_repo() / ".env")  # shell exports still win


def main(argv: list[str] | None = None) -> None:
    _load_env()
    parser = argparse.ArgumentParser(prog="abrctl")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scripts")
    run_p = sub.add_parser("run")
    run_p.add_argument("script_id")
    run_p.add_argument("--param", action="append", default=[])
    run_p.add_argument("--reason", default="")
    run_p.add_argument("--priority", type=int, default=100)
    status_p = sub.add_parser("status")
    status_p.add_argument("run_id", nargs="?")
    cancel_p = sub.add_parser("cancel")
    cancel_p.add_argument("run_id")
    tail_p = sub.add_parser("tail")
    tail_p.add_argument("run_id")
    runs_p = sub.add_parser("runs")
    runs_p.add_argument("--since")
    runs_p.add_argument("--status")
    runs_p.add_argument("--script")
    sched = sub.add_parser("schedule")
    sched_sub = sched.add_subparsers(dest="sch", required=True)
    sched_sub.add_parser("list")
    add_p = sched_sub.add_parser("add")
    add_p.add_argument("script_id")
    add_p.add_argument("--interval", type=int, required=True)
    for name in ("enable", "disable"):
        flag = sched_sub.add_parser(name)
        flag.add_argument("schedule_id")
    sub.add_parser("serve")
    args = parser.parse_args(argv)
    state = _state()
    init(state)
    if args.cmd == "scripts":
        for script in list_scripts(state):
            print(f"{script['script_id']}  {script['display_name']}  {_ip(script['tags']) or ''}")
    elif args.cmd == "run":
        params = {}
        for item in args.param:
            key, sep, value = item.partition("=")
            if not sep:
                raise SystemExit(f"param must be k=v, got {item}")
            params[key] = value
        print(enqueue(state, args.script_id, params, getpass.getuser(), args.reason, args.priority))
    elif args.cmd == "status":
        if args.run_id:
            _show(get_run(state, args.run_id))
        else:
            page = query_runs(state, status="running", limit=50)
            queued = query_runs(state, status="queued", limit=50)
            for run in page["runs"] + queued["runs"]:
                _show(run)
    elif args.cmd == "cancel":
        request_cancel(state, args.run_id, getpass.getuser())
    elif args.cmd == "tail":
        run = get_run(state, args.run_id)
        path = Path(run["run_dir"] or "") / "stdout.log"
        if not path.exists():
            print("no stdout")
            return
        print("\n".join(path.read_text(errors="replace").splitlines()[-80:]))
    elif args.cmd == "runs":
        for run in query_runs(state, args.script, args.status, _since(args.since))["runs"]:
            _show(run)
    elif args.cmd == "schedule":
        if args.sch == "list":
            for schedule in list_schedules(state):
                print(
                    f"{schedule['schedule_id']}  {schedule['script_id']}  "
                    f"every {schedule['interval_s']}s  enabled={schedule['enabled']}"
                )
        elif args.sch == "add":
            print(add_schedule(state, args.script_id, args.interval))
        else:
            set_schedule(state, args.schedule_id, args.sch == "enable")
    elif args.cmd == "serve":
        stop = threading.Event()

        def _stop(signum, frame):
            del signum, frame
            stop.set()

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
        serve(state, stop)
