"""Custom drivers from chat: GPT 6 Luna writes a brief, the GPT 6.1 Terra custom-driver agent writes the driver.

build() copies protocol_runs/ and utils/ into a private workspace, where the agent writes custom_driver.json
(a spec, see abr_runner.custom_drivers.clean_spec) or custom_driver.py, checking it as saving would. The result
is saved as one of the user's custom drivers. The repo is not touched.

The agent is attached to the touchscreen only when the robot has no queued or running driver and no current
run. Afterwards a run it created and never started is closed, and the screen goes back to the dashboard.
"""

from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from abr_orchestrator.driver_fixes import CODE_DIRS
from abr_runner import custom_drivers, runner

SPEC, CODE = "custom_driver.json", "custom_driver.py"
# playwright-cli's socket goes under the sandbox's TMPDIR, inside the workspace, and macOS caps socket
# paths at 104 bytes: sandbox/workspaces/<uuid> is too deep.
WORKSPACES = Path(__file__).resolve().parents[1] / ".tmp"
HEADERS = {"opentrons-version": "*"}


def read(root: Path, robot_ip: str, *, allow_code: bool) -> dict:
    """What the agent wrote, checked like save_driver checks it, or ValueError naming the problem."""
    spec, code = root / SPEC, root / CODE
    if spec.is_file() and code.is_file():
        raise ValueError(f"write {SPEC} or {CODE}, not both")
    if spec.is_file():
        try:
            return {"kind": "spec", "spec": custom_drivers.clean_spec(json.loads(spec.read_text()))}
        except json.JSONDecodeError as exc:
            raise ValueError(f"{SPEC} line {exc.lineno}: {exc.msg}") from None
    if code.is_file():
        if not allow_code:
            raise ValueError(f"this user may not save Python drivers; express the driver as {SPEC}")
        return {"kind": "code", "code": custom_drivers.check_code(code.read_text(), robot_ip)}
    raise ValueError(f"write {SPEC} (or {CODE}) at the sandbox root")


async def odd_blocked(state_dir: Path, robot_ip: str, client) -> str | None:
    """Why the agent may not use the touchscreen now, or None when it may."""
    # ponytail: checked once at the start, and which taps are off limits is the prompt's rule, as for the
    # screen agent. A driver started mid-build is not stopped; hold a per-robot lock if that bites.
    for script in runner.list_scripts(state_dir):
        if runner._ip(script["tags"]) != robot_ip:
            continue
        for status in ("queued", "running"):
            if runner.query_runs(state_dir, script_id=script["script_id"], status=status, limit=1)["runs"]:
                return f"driver {script['script_id']} is {status} on this robot"
    try:
        response = await client.get(f"http://{robot_ip}:31950/runs?pageLength=1", headers=HEADERS, timeout=10)
        response.raise_for_status()
        latest = (response.json().get("data") or [{}])[-1]
    except Exception as exc:
        return f"the robot did not answer ({type(exc).__name__})"
    if latest.get("current"):
        return f"run {latest.get('id')} is open on the robot ({latest.get('status')})"
    return None


async def tidy(robot_ip: str, since: datetime, client) -> list[str]:
    """Close runs created since ``since`` that never started, then get the screen to the dashboard."""
    from agent import agent_runner

    closed = []
    response = await client.get(f"http://{robot_ip}:31950/runs?pageLength=5", headers=HEADERS, timeout=10)
    for run in response.json().get("data") or []:
        created = datetime.fromisoformat(run.get("createdAt") or "1970-01-01T00:00:00+00:00")
        if run.get("current") and run.get("status") == "idle" and created >= since:
            await client.patch(
                f"http://{robot_ip}:31950/runs/{run['id']}", headers=HEADERS, json={"data": {"current": False}}, timeout=10
            )
            closed.append(run["id"])
    if not agent_runner._on_dashboard(robot_ip):
        await agent_runner.dashboard_agent(robot_ip, trigger="custom_driver")
    return closed


async def build(robot: str, robot_ip: str, text: str, *, owner: str, by: str, allow_code: bool, trigger: str | None = None) -> dict:
    """Brief, agent, save. Returns the saved driver and the agent's explanation, or an error."""
    import httpx2 as httpx

    from abr_orchestrator import driver_brief, robots_api
    from agent import agent_runner, build_prompts

    state = runner._state()
    async with httpx.AsyncClient() as client:
        brief = await driver_brief.write(robot, await robots_api.protocol_list(robot_ip, client), text)
        blocked = await odd_blocked(state, robot_ip, client)
        root = WORKSPACES / uuid.uuid4().hex[:8]
        since = datetime.now(timezone.utc)
        closed: list[str] = []
        try:
            for folder in CODE_DIRS:
                shutil.copytree(runner._repo() / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
            prompt = build_prompts.build_custom_driver_prompt(robot, robot_ip, text, brief, blocked)
            explanation = await agent_runner.custom_driver_agent(
                robot_ip, root, prompt, odd=blocked is None, allow_code=allow_code,
                check=lambda: read(root, robot_ip, allow_code=allow_code), trigger=trigger,
            )
            found = read(root, robot_ip, allow_code=allow_code)
        except ValueError as exc:
            return {"error": str(exc), "brief": brief}
        finally:
            shutil.rmtree(root, True)
            if blocked is None:
                try:
                    closed = await tidy(robot_ip, since, client)
                except Exception as exc:
                    closed = [f"cleanup failed ({type(exc).__name__}: {exc}); check the touchscreen"]
    saved = custom_drivers.save_driver(
        state, {"name": brief["name"], "robot": robot, **found, "prompt": text, "brief": brief}, robot_ip=robot_ip, by=by, owner=owner,
    )
    return {"driver": saved, "explanation": explanation, "touchscreen": blocked or "used", "closed_runs": closed}
