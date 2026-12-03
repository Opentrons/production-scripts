"""Automations: start the drivers of several robots on a cron schedule, or after a new Opentrons
release on GitHub. Each start is an ordinary driver run (main.py <robot>) with the automation's
shift, start leg and runtime parameter values, so the runner treats it like any other.

A release starts the drivers of release_robots with release=<tag>; the driver puts the robot on
that release (utils/update.py) before its first protocol.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

from abr_runner import custom_drivers, runner

GITHUB_RELEASES = "https://api.github.com/repos/Opentrons/opentrons/releases"
RELEASE_POLL_S = 600
_FLEX_TAG = re.compile(r"^v\d+\.\d+\.\d+(-[a-z]+\.\d+)?$")
_FIELDS = ("name", "robots", "mode", "start", "rtp", "cron", "release_robots", "enabled")
_JSON = ("robots", "rtp", "release_robots")
_CRON = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
_release = {"at": None, "tag": None}


def parse_cron(expr: str) -> tuple[list[set[int]], bool, bool]:
    """minute hour day-of-month month day-of-week, with *, lists, ranges and /steps. 0 and 7 are Sunday."""
    fields = str(expr).split()
    if len(fields) != 5:
        raise ValueError("cron needs five fields: minute hour day month weekday")
    sets = []
    for text, (lo, hi) in zip(fields, _CRON):
        found: set[int] = set()
        for part in text.split(","):
            span, _, step = part.partition("/")
            try:
                if span == "*":
                    a, b = lo, hi
                elif "-" in span:
                    a, b = (int(n) for n in span.split("-", 1))
                else:
                    a = int(span)
                    b = hi if step else a
                every = int(step or 1)
            except ValueError:
                raise ValueError(f"bad cron field {text!r}") from None
            if not (lo <= a <= b <= hi) or every < 1:
                raise ValueError(f"bad cron field {text!r}")
            found.update(range(a, b + 1, every))
        sets.append(found)
    if 7 in sets[4]:
        sets[4].add(0)
    return sets, fields[2] == "*", fields[4] == "*"


def _day_matches(parsed, day) -> bool:
    (_, _, doms, months, dows), any_dom, any_dow = parsed
    if day.month not in months:
        return False
    dom, dow = day.day in doms, day.isoweekday() % 7 in dows
    if any_dom or any_dow:
        return dom and dow
    # Vixie cron: with both day fields restricted, either one matching is enough.
    return dom or dow


def cron_matches(expr: str, when: datetime) -> bool:
    parsed = parse_cron(expr)
    minutes, hours = parsed[0][0], parsed[0][1]
    return when.minute in minutes and when.hour in hours and _day_matches(parsed, when)


def next_fire(expr: str, after: datetime) -> datetime | None:
    """The first minute after `after` the cron matches, within a year."""
    parsed = parse_cron(expr)
    minutes, hours = sorted(parsed[0][0]), sorted(parsed[0][1])
    for offset in range(367):
        day = (after + timedelta(days=offset)).date()
        if not _day_matches(parsed, day):
            continue
        for hour in hours:
            for minute in minutes:
                when = datetime(day.year, day.month, day.day, hour, minute)
                if when > after:
                    return when
    return None


def _decode(row) -> dict:
    found = dict(row)
    for key in _JSON:
        found[key] = json.loads(found[key] or ("{}" if key == "rtp" else "[]"))
    found["enabled"] = bool(found["enabled"])
    found["next_run"] = None
    if found["enabled"] and found["cron"]:
        when = next_fire(found["cron"], datetime.now())
        found["next_run"] = when.astimezone().isoformat() if when else None
    return found


def list_automations(state_dir: Path, *, owner: str | None) -> list[dict]:
    """owner=None is every automation, for the scheduler."""
    con = runner._con(state_dir)
    try:
        rows = con.execute("SELECT * FROM automations WHERE (? IS NULL OR owner_id=?) ORDER BY created_at", (owner, owner))
        return [_decode(row) for row in rows]
    finally:
        con.close()


def get_automation(state_dir: Path, automation_id: str, *, owner: str | None) -> dict:
    con = runner._con(state_dir)
    try:
        row = con.execute(
            "SELECT * FROM automations WHERE automation_id=? AND (? IS NULL OR owner_id=?)", (automation_id, owner, owner)
        ).fetchone()
    finally:
        con.close()
    if row is None:
        raise LookupError(automation_id)
    return _decode(row)


def _clean(state_dir: Path, body: dict) -> dict:
    """The automation fields from a request body, or ValueError naming the first bad one."""
    drivers = [script_id for script_id, _ in runner.CATALOG] + custom_drivers.registered(state_dir)
    props = runner._DRIVER_SCHEMA["properties"]
    name = str(body.get("name") or "").strip()
    robots = body.get("robots") or []
    release_robots = body.get("release_robots") or []
    rtp = body.get("rtp") or {}
    cron = str(body.get("cron") or "").strip() or None
    mode = body.get("mode") or "24/7"
    start = body.get("start") or "forward"
    if not name:
        raise ValueError("name is required")
    if not isinstance(robots, list) or not robots or any(robot not in drivers for robot in robots):
        raise ValueError(f"robots must be one or more of {drivers}")
    if not isinstance(release_robots, list) or any(robot not in robots for robot in release_robots):
        raise ValueError("release robots must be robots in this automation")
    if mode not in props["mode"]["enum"]:
        raise ValueError(f"mode must be one of {props['mode']['enum']}")
    if start not in props["start"]["enum"]:
        raise ValueError(f"start must be one of {props['start']['enum']}")
    if cron:
        parse_cron(cron)
    if not isinstance(rtp, dict):
        raise ValueError("rtp must be {robot: {protocol: {variable: value}}}")
    for robot, protocols in rtp.items():
        if robot not in robots or not isinstance(protocols, dict):
            raise ValueError(f"rtp names a robot not in this automation: {robot}")
        for values in protocols.values():
            if not isinstance(values, dict) or any(
                not isinstance(value, (bool, int, float, str)) for value in values.values()
            ):
                raise ValueError(f"rtp values for {robot} must be numbers, text or true/false")
    return {
        "name": name,
        "robots": robots,
        "mode": mode,
        "start": start,
        "rtp": {robot: protocols for robot, protocols in rtp.items() if protocols},
        "cron": cron,
        "release_robots": release_robots,
        "enabled": bool(body.get("enabled", True)),
    }


def save_automation(state_dir: Path, body: dict, automation_id: str | None = None, by: str = "", *, owner: str) -> dict:
    fields = _clean(state_dir, body)
    values = [json.dumps(fields[key]) if key in _JSON else fields[key] for key in _FIELDS]
    con = runner._con(state_dir)
    try:
        if automation_id is None:
            automation_id = str(runner._uuid7())
            con.execute(
                f"INSERT INTO automations (automation_id, {', '.join(_FIELDS)}, created_by, created_at, owner_id) "
                f"VALUES (?, {', '.join('?' for _ in _FIELDS)}, ?, ?, ?)",
                (automation_id, *values, by, runner._now(), owner),
            )
        else:
            # Turning the release add-on off forgets the last release, so turning it on again
            # starts from the newest release then instead of updating to one already out.
            forget = "" if fields["release_robots"] else ", release_tag=NULL"
            cur = con.execute(
                f"UPDATE automations SET {', '.join(f'{key}=?' for key in _FIELDS)}{forget} WHERE automation_id=? AND owner_id=?",
                (*values, automation_id, owner),
            )
            if not cur.rowcount:
                raise LookupError(automation_id)
    finally:
        con.close()
    return get_automation(state_dir, automation_id, owner=owner)


def delete_automation(state_dir: Path, automation_id: str, *, owner: str) -> None:
    con = runner._con(state_dir)
    try:
        if not con.execute("DELETE FROM automations WHERE automation_id=? AND owner_id=?", (automation_id, owner)).rowcount:
            raise LookupError(automation_id)
    finally:
        con.close()


def claim_unowned(state_dir: Path, owner: str) -> None:
    runner.init(state_dir)
    con = runner._con(state_dir)
    try:
        con.execute("UPDATE automations SET owner_id=? WHERE owner_id IS NULL", (owner,))
    finally:
        con.close()


def _set(state_dir: Path, automation_id: str, **fields) -> None:
    con = runner._con(state_dir)
    try:
        con.execute(
            f"UPDATE automations SET {', '.join(f'{key}=?' for key in fields)} WHERE automation_id=?",
            (*fields.values(), automation_id),
        )
    finally:
        con.close()


def _busy(state_dir: Path, robot: str) -> bool:
    """Whether any driver of this driver's robot (same IP) is queued or running."""
    scripts = runner.list_scripts(state_dir)
    ip = next((runner._ip(script["tags"]) for script in scripts if script["script_id"] == robot), None)
    same = [script["script_id"] for script in scripts if ip and runner._ip(script["tags"]) == ip] or [robot]
    return any(
        runner.query_runs(state_dir, script_id=script_id, status=status, limit=1)["runs"]
        for script_id in same
        for status in ("queued", "running")
    )


def fire(
    state_dir: Path, automation: dict, release: str | None = None, by: str = "", now: datetime | None = None
) -> dict[str, str | None]:
    """Queue a driver run per robot: {robot: run_id}. A robot whose driver is already queued or
    running is skipped (None) on a cron or manual start. A release run is queued behind it instead,
    so the update waits until that driver stops."""
    _set(state_dir, automation["automation_id"], last_fired=(now or datetime.now()).strftime("%Y-%m-%dT%H:%M"))
    robots = automation["release_robots"] if release else automation["robots"]
    reason = f"release {release}" if release else ("run now" if by else "schedule")
    started: dict[str, str | None] = {}
    for robot in robots:
        if not release and _busy(state_dir, robot):
            started[robot] = None
            continue
        params = {"mode": automation["mode"], "start": automation["start"]}
        if automation["rtp"].get(robot):
            params["rtp"] = automation["rtp"][robot]
        if release:
            params["release"] = release
        started[robot] = runner.enqueue(
            state_dir, robot, params,
            requested_by=by or f"automation {automation['name']}",
            reason=f"automation {automation['name']}: {reason}",
        )
    return started


def github_headers() -> dict:
    token = os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN")
    return {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})}


def flex_releases() -> list[dict]:
    """Published Opentrons releases that carry a Flex system image, newest version first."""
    response = requests.get(f"{GITHUB_RELEASES}?per_page=100", headers=github_headers(), timeout=15)
    response.raise_for_status()
    found = [
        release for release in response.json()
        if not release.get("draft") and _FLEX_TAG.match(release.get("tag_name") or "")
        and any(asset["name"].startswith("ot3-system") and asset["name"].endswith(".zip") for asset in release.get("assets") or [])
    ]
    return sorted(found, key=lambda release: runner.version_key(release["tag_name"]), reverse=True)


def latest_release() -> str | None:
    """The highest Flex release tag, polled at most every RELEASE_POLL_S. The last answer on a GitHub error."""
    if _release["at"] is not None and time.monotonic() - _release["at"] < RELEASE_POLL_S:
        return _release["tag"]
    _release["at"] = time.monotonic()
    try:
        releases = flex_releases()
        _release["tag"] = releases[0]["tag_name"] if releases else _release["tag"]
    except (requests.RequestException, ValueError) as exc:
        print(f"could not list Opentrons releases: {exc}", flush=True)
    return _release["tag"]


def tick(state_dir: Path, now: datetime | None = None) -> int:
    """Fire automations whose cron matches this local minute, and those watching for a new release."""
    now = now or datetime.now()
    minute = now.strftime("%Y-%m-%dT%H:%M")
    fired = 0
    automations = [automation for automation in list_automations(state_dir, owner=None) if automation["enabled"]]
    for automation in automations:
        if automation["cron"] and automation["last_fired"] != minute and cron_matches(automation["cron"], now):
            fire(state_dir, automation, now=now)
            fired += 1
    watching = [automation for automation in automations if automation["release_robots"]]
    tag = latest_release() if watching else None
    for automation in watching:
        if tag and automation["release_tag"] != tag:
            _set(state_dir, automation["automation_id"], release_tag=tag)
            # The first release seen is where the automation starts watching, not a new one.
            if automation["release_tag"] is not None:
                fire(state_dir, automation, release=tag)
                fired += 1
    return fired
