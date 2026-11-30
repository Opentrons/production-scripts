"""Custom drivers: soak drivers a person builds in the UI or the custom-driver agent writes.

A spec driver is data: the Launch options of one or two protocols and how to loop them
(utils/custom_driver.py runs it). A code driver is a module shaped like protocol_runs/abr6.py.
Edits change the draft (spec or code). Approval copies the draft to live_spec or live_code and
registers the runner script custom-<driver_id>, which runs `python main.py custom-<driver_id>`.
A driver reads its live copy when it starts, so an approval takes effect on the next start.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from abr_runner import runner

PREFIX = "custom-"
KINDS = ("spec", "code")
# Legs each loop takes: forward and reverse, one protocol over and over, or one pass then stop.
LOOPS = {"forward_reverse": (2,), "single_repeat": (1,), "once": (1, 2)}
# Same defaults as utils.launch.Launch.
FLAGS = {"confirm_values": True, "apply_offsets": True, "proceed_to_run": True, "confirm_placements": False}
CAMERA = ("enabled", "live_video", "error_image_capture")
AGENTS = ("summary_agent", "jira_agent")
STEP_ROLES = ("button", "checkbox", "radio", "option", "tab", "link")
_DATE = re.compile(r"^\d{1,2}/\d{1,2}/\d{2}$")
_ID = re.compile(r"^[0-9a-f]{12}$")
_JSON = ("spec", "live_spec", "brief")


def _step(step, where: str) -> dict:
    if isinstance(step, dict) and set(step) == {"text"} and isinstance(step["text"], str) and step["text"].strip():
        return {"text": step["text"].strip()}
    if (
        isinstance(step, dict) and set(step) == {"role", "name"} and step["role"] in STEP_ROLES
        and isinstance(step["name"], str) and step["name"].strip()
    ):
        return {"role": step["role"], "name": step["name"].strip()}
    raise ValueError(f"{where}: a setup step is {{text}} or {{role, name}} with role one of {list(STEP_ROLES)}")


def _leg(leg, where: str) -> dict:
    if not isinstance(leg, dict):
        raise ValueError(f"{where} must be an object")
    protocol = str(leg.get("protocol") or "").strip()
    date_added = str(leg.get("date_added") or "").strip()
    if not protocol:
        raise ValueError(f"{where} needs a protocol name")
    if not _DATE.match(date_added):
        raise ValueError(f"{where}: date_added is the protocol list's Date Added, like 9/17/26")
    rtp = leg.get("rtp") or {}
    if not isinstance(rtp, dict) or any(
        not isinstance(name, str) or not isinstance(value, (bool, int, float, str)) for name, value in rtp.items()
    ):
        raise ValueError(f"{where}: rtp is {{variableName: number, text or true/false}}")
    camera = leg.get("camera")
    if camera is not None and (
        not isinstance(camera, dict) or set(camera) - set(CAMERA) or not all(isinstance(v, bool) for v in camera.values())
    ):
        raise ValueError(f"{where}: camera is {{{', '.join(CAMERA)}}} with true/false values")
    steps = leg.get("setup_steps") or []
    if not isinstance(steps, list):
        raise ValueError(f"{where}: setup_steps must be a list")
    return {
        "protocol": protocol,
        "date_added": date_added,
        "rtp": rtp,
        **{flag: bool(leg.get(flag, default)) for flag, default in FLAGS.items()},
        "camera": camera or None,
        "setup_steps": [_step(step, where) for step in steps],
    }


def clean_spec(spec) -> dict:
    """The spec with defaults filled in, or ValueError naming the first bad field."""
    if not isinstance(spec, dict):
        raise ValueError("spec must be an object")
    loop = spec.get("loop") or "forward_reverse"
    if loop not in LOOPS:
        raise ValueError(f"loop must be one of {list(LOOPS)}")
    legs = spec.get("legs")
    if not isinstance(legs, list) or len(legs) not in LOOPS[loop]:
        raise ValueError(f"loop {loop} takes {' or '.join(map(str, LOOPS[loop]))} protocol(s)")
    agents = spec.get("agents") or {}
    if not isinstance(agents, dict):
        raise ValueError(f"agents is {{{', '.join(AGENTS)}}}")
    return {
        "loop": loop,
        "legs": [_leg(leg, f"protocol {n}") for n, leg in enumerate(legs, 1)],
        "agents": {name: bool(agents.get(name, True)) for name in AGENTS},
    }


def check_code(code, robot_ip: str) -> str:
    """Code that parses and defines ROBOT_IP = robot_ip and launches(page), or ValueError."""
    if not isinstance(code, str) or not code.strip():
        raise ValueError("code is empty")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(f"line {exc.lineno}: {exc.msg}") from None
    ips = [
        node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "ROBOT_IP" for t in node.targets)
        and isinstance(node.value, ast.Constant)
    ]
    if ips != [robot_ip]:
        raise ValueError(f"code must set ROBOT_IP = {robot_ip!r} once")
    if not any(isinstance(node, ast.FunctionDef) and node.name == "launches" for node in tree.body):
        raise ValueError("code must define launches(page)")
    return code


def _decode(row) -> dict:
    found = dict(row)
    for key in _JSON:
        found[key] = json.loads(found[key]) if found[key] else None
    draft, live = (found["spec"], found["live_spec"]) if found["kind"] == "spec" else (found["code"], found["live_code"])
    found["status"] = "draft" if live is None else "approved" if live == draft else "changed"
    return found


def list_drivers(state_dir: Path, *, owner: str | None, robot: str | None = None) -> list[dict]:
    con = runner._con(state_dir)
    try:
        rows = con.execute(
            "SELECT * FROM custom_drivers WHERE (? IS NULL OR owner_id=?) AND (? IS NULL OR robot=?) ORDER BY created_at",
            (owner, owner, robot, robot),
        )
        return [_decode(row) for row in rows]
    finally:
        con.close()


def get_driver(state_dir: Path, driver_id: str, *, owner: str | None) -> dict:
    con = runner._con(state_dir)
    try:
        row = con.execute(
            "SELECT * FROM custom_drivers WHERE driver_id=? AND (? IS NULL OR owner_id=?)", (driver_id, owner, owner)
        ).fetchone()
    finally:
        con.close()
    if row is None:
        raise LookupError(driver_id)
    return _decode(row)


def save_driver(
    state_dir: Path, body: dict, driver_id: str | None = None, *, robot_ip: str | None, by: str, owner: str
) -> dict:
    """Create (driver_id None) or edit a draft. robot_ip is the robot's address, None if unknown."""
    name = str(body.get("name") or "").strip()
    robot = str(body.get("robot") or "").strip()
    kind = body.get("kind") or "spec"
    if not name:
        raise ValueError("name is required")
    if not robot or not robot_ip:
        raise ValueError(f"unknown robot {robot!r}")
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {list(KINDS)}")
    spec = json.dumps(clean_spec(body.get("spec"))) if kind == "spec" else None
    code = check_code(body.get("code"), robot_ip) if kind == "code" else None
    brief = json.dumps(body["brief"]) if body.get("brief") is not None else None
    fields = {"name": name, "robot": robot, "robot_ip": robot_ip, "kind": kind, "spec": spec, "code": code}
    now = runner._now()
    con = runner._con(state_dir)
    try:
        if driver_id is None:
            driver_id = runner._uuid7().hex[-12:]
            con.execute(
                "INSERT INTO custom_drivers (driver_id, name, robot, robot_ip, kind, spec, code, prompt, brief, "
                "owner_id, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (driver_id, *fields.values(), body.get("prompt"), brief, owner, by, now, now),
            )
        else:
            current = con.execute(
                "SELECT robot_ip, kind, script_id FROM custom_drivers WHERE driver_id=? AND owner_id=?", (driver_id, owner)
            ).fetchone()
            if current is None:
                raise LookupError(driver_id)
            if current["script_id"] and (current["robot_ip"], current["kind"]) != (robot_ip, kind):
                raise ValueError("an approved driver keeps its robot and kind; make a new driver instead")
            con.execute(
                f"UPDATE custom_drivers SET {', '.join(f'{key}=?' for key in fields)}, updated_at=? WHERE driver_id=?",
                (*fields.values(), now, driver_id),
            )
    finally:
        con.close()
    return get_driver(state_dir, driver_id, owner=owner)


def _active(state_dir: Path, script_id: str | None) -> bool:
    return bool(script_id) and any(
        runner.query_runs(state_dir, script_id=script_id, status=status, limit=1)["runs"] for status in ("queued", "running")
    )


def approve_driver(state_dir: Path, driver_id: str, by: str, *, owner: str) -> dict:
    """Make the draft the version the runner runs, and register its script."""
    driver = get_driver(state_dir, driver_id, owner=owner)
    script_id = PREFIX + driver_id
    if driver["kind"] == "spec":
        live = {"live_spec": json.dumps(clean_spec(driver["spec"])), "live_code": None}
    else:
        live = {"live_spec": None, "live_code": check_code(driver["code"], driver["robot_ip"])}
    runner.upsert_script(
        state_dir,
        script_id,
        ["{python}", "main.py", script_id],
        timeout_s=runner._SOAK_S,
        tags=[f"ip:{driver['robot_ip']}", "custom"],
        workdir=str(runner._repo()),
        params_schema=runner._DRIVER_SCHEMA,
        display_name=driver["name"],
    )
    con = runner._con(state_dir)
    try:
        con.execute("UPDATE scripts SET enabled=1 WHERE script_id=?", (script_id,))
        con.execute(
            "UPDATE custom_drivers SET live_spec=?, live_code=?, script_id=?, approved_by=?, approved_at=? WHERE driver_id=?",
            (live["live_spec"], live["live_code"], script_id, by, runner._now(), driver_id),
        )
    finally:
        con.close()
    return get_driver(state_dir, driver_id, owner=owner)


def delete_driver(state_dir: Path, driver_id: str, *, owner: str) -> None:
    """Delete the driver and turn its script off. Its past runs stay in the registry."""
    driver = get_driver(state_dir, driver_id, owner=owner)
    if _active(state_dir, driver["script_id"]):
        raise ValueError(f"{driver['name']} is queued or running; stop its driver first")
    con = runner._con(state_dir)
    try:
        con.execute("DELETE FROM custom_drivers WHERE driver_id=?", (driver_id,))
        if driver["script_id"]:
            con.execute("UPDATE scripts SET enabled=0 WHERE script_id=?", (driver["script_id"],))
    finally:
        con.close()


def registered(state_dir: Path) -> list[str]:
    """Script ids of approved custom drivers, oldest first."""
    if not (Path(state_dir) / "registry.db").is_file():
        return []
    con = runner._con(state_dir)
    try:
        rows = con.execute(
            "SELECT custom_drivers.script_id FROM custom_drivers JOIN scripts USING (script_id) "
            "WHERE scripts.enabled=1 ORDER BY custom_drivers.created_at"
        )
        return [row["script_id"] for row in rows]
    except Exception:
        return []
    finally:
        con.close()


def load_live(state_dir: Path, script_id: str) -> dict:
    """The approved version of custom-<id>, for the driver process."""
    driver_id = script_id.removeprefix(PREFIX)
    if not script_id.startswith(PREFIX) or not _ID.match(driver_id):
        raise LookupError(f"{script_id} is not a custom driver")
    try:
        driver = get_driver(state_dir, driver_id, owner=None)
    except LookupError:
        raise LookupError(f"{script_id} is not a saved custom driver; it may have been deleted") from None
    if driver["live_spec"] is None and driver["live_code"] is None:
        raise LookupError(f"{script_id} ({driver['name']}) has not been approved")
    return driver
