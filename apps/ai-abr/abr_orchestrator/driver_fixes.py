"""Driver code fixes: an agent edits a copy of the driver code, a person approves the diff.

propose() copies protocol_runs/ and utils/ into a private workspace, runs the driver agent
there, and saves what changed under <state>/driver-fixes/<id>.json. The repo is not touched.
apply() writes those files into the repo, only if each one is still what the agent started
from. A driver loads its code when it starts, so a fix takes effect on the next start.
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from abr_runner.runner import _repo, _state

CODE_DIRS = ("protocol_runs", "utils")


def _dir() -> Path:
    return _state() / "driver-fixes"


def _code(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): path.read_text()
        for folder in CODE_DIRS
        for path in sorted((root / folder).rglob("*.py"))
    }


def _diff(before: dict[str, str], after: dict[str, str]) -> str:
    return "".join(
        "".join(difflib.unified_diff(
            before.get(path, "").splitlines(True), text.splitlines(True), f"a/{path}", f"b/{path}"
        ))
        for path, text in after.items()
    )


def _broken(files: dict[str, str]) -> list[str]:
    errors = []
    for path, text in files.items():
        try:
            compile(text, path, "exec")
        except SyntaxError as exc:
            errors.append(f"{path}:{exc.lineno}: {exc.msg}")
    return errors


async def propose(script_id: str, robot_ip: str, error: str, *, trigger: str | None = None) -> dict:
    """Run the driver agent on a copy of the code. Returns its explanation, the diff, and a fix_id
    when there is a change that compiles."""
    from agent import agent_runner, build_prompts
    from agent.workspace import workspaces_root
    from utils.checkpoint import load_checkpoint

    repo = _repo()
    before = _code(repo)
    root = workspaces_root() / f"driver-{uuid.uuid4().hex}"
    root.mkdir(parents=True, exist_ok=True)
    try:
        for folder in CODE_DIRS:
            shutil.copytree(repo / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
        prompt = build_prompts.build_driver_prompt(script_id, robot_ip, error, load_checkpoint(robot_ip))
        explanation = await agent_runner.driver_agent(robot_ip, root, prompt, trigger=trigger)
        after = _code(root)
    finally:
        shutil.rmtree(root, True)
    changed = {path: text for path, text in after.items() if before.get(path) != text}
    fix = {
        "fix_id": None,
        "script_id": script_id,
        "explanation": explanation,
        "diff": _diff(before, changed),
        "compile_errors": _broken(changed),
    }
    if changed and not fix["compile_errors"]:
        fix["fix_id"] = uuid.uuid4().hex[:12]
        _dir().mkdir(parents=True, exist_ok=True)
        record = {
            **fix,
            "robot_ip": robot_ip,
            "error": error[:4000],
            "files": {path: {"before": before.get(path), "after": text} for path, text in changed.items()},
            "created_at": datetime.now(timezone.utc).isoformat(),
            "applied_at": None,
        }
        (_dir() / f"{fix['fix_id']}.json").write_text(json.dumps(record, indent=2))
    return fix


def apply(fix_id: str, applied_by: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{12}", fix_id or ""):
        raise ValueError(f"unknown fix {fix_id!r}")
    path = _dir() / f"{fix_id}.json"
    if not path.is_file():
        raise ValueError(f"unknown fix {fix_id!r}")
    fix = json.loads(path.read_text())
    if fix.get("applied_at"):
        raise ValueError(f"fix {fix_id} was already applied at {fix['applied_at']}")
    repo = _repo()
    for rel, change in fix["files"].items():
        if rel.split("/")[0] not in CODE_DIRS or ".." in rel.split("/"):
            raise ValueError(f"fix {fix_id} touches {rel}, outside the driver code")
        target = repo / rel
        current = target.read_text() if target.is_file() else None
        if current != change["before"]:
            raise ValueError(f"{rel} changed since fix {fix_id} was proposed; ask for a new fix")
    for rel, change in fix["files"].items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(change["after"])
    fix["applied_at"] = datetime.now(timezone.utc).isoformat()
    fix["applied_by"] = applied_by
    path.write_text(json.dumps(fix, indent=2))
    return {"fix_id": fix_id, "script_id": fix["script_id"], "files": sorted(fix["files"])}
