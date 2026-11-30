"""Agents keep working when <root>/.agents belongs to another user (abr6, 2026-10-13).

`sudo chown -R admin:admin /opt/abr` handed sandbox/.agents to admin while the services
run as abr. The SDK chmods .agents on every session start, so every robot agent failed
before its first turn and ensure_dashboard respawned one every 45 s with no reason shown.

A non-owner's chmod is refused by the kernel; locally the owner always may chmod, so the
refusal is simulated at os.chmod and everything after it (rename, the real SDK session
copying the skills again) runs for real.
"""

import asyncio
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.sandbox import Manifest
from agents.sandbox.capabilities import Skills
from agents.sandbox.entries import LocalDir
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient

import abr_runner
from agent import activity, agent_setup
from utils import page as page_mod


def _root(tmp: Path) -> Path:
    root = tmp / "sandbox"
    (root / "skills" / "odd").mkdir(parents=True)
    (root / "skills" / "odd" / "SKILL.md").write_text("---\nname: odd\ndescription: screen map\n---\nmap\n")
    (root / ".agents" / "odd").mkdir(parents=True)
    (root / ".agents" / "odd" / "SKILL.md").write_text("old copy\n")
    return root


def _not_owner(path: Path):
    real = os.chmod

    def chmod(p, mode, *a, **k):
        if Path(p) == path:
            raise PermissionError(1, "Operation not permitted", str(p))
        return real(p, mode, *a, **k)

    return chmod


async def _start(root: Path) -> None:
    manifest = Skills(from_=LocalDir(src=root / "skills")).process_manifest(Manifest(root=str(root)))
    session = await UnixLocalSandboxClient().create(manifest=manifest)
    await session.start()
    await session.stop()


def test_owned_or_missing_is_left_alone(tmp: Path) -> None:
    root = _root(tmp / "owned")
    agent_setup.claim_skills_dir(root)
    assert (root / ".agents" / "odd" / "SKILL.md").read_text() == "old copy\n"
    empty = tmp / "empty"
    empty.mkdir()
    agent_setup.claim_skills_dir(empty)
    assert not (empty / ".agents").exists()


def test_foreign_copy_is_moved_aside_and_the_sdk_recreates_it(tmp: Path) -> None:
    root = _root(tmp / "foreign")
    agent_setup.os.chmod = _not_owner(root / ".agents")
    try:
        agent_setup.claim_skills_dir(root)
    finally:
        agent_setup.os.chmod = os.chmod
    stale = [p.name for p in root.iterdir() if p.name.startswith(".agents-stale-")]
    assert len(stale) == 1 and stale[0].startswith(f".agents-stale-{os.getuid()}-"), stale
    assert (root / stale[0] / "odd" / "SKILL.md").read_text() == "old copy\n"
    assert not (root / ".agents").exists()

    cwd = os.getcwd()
    os.chdir(tmp)  # the SDK reads skills from under the cwd, like /opt/abr on the Pi
    try:
        asyncio.run(_start(root))
    finally:
        os.chdir(cwd)
    assert (root / ".agents" / "odd" / "SKILL.md").read_text().endswith("map\n")
    assert (root / ".agents").stat().st_uid == os.getuid()


def test_unmovable_copy_names_the_fix(tmp: Path) -> None:
    root = _root(tmp / "stuck")
    agent_setup.os.chmod = _not_owner(root / ".agents")
    os.chmod(root, 0o555)
    try:
        agent_setup.claim_skills_dir(root)
    except RuntimeError as e:
        assert "sudo chown -R" in str(e) and str(root / ".agents") in str(e), e
    else:
        raise AssertionError("expected RuntimeError")
    finally:
        agent_setup.os.chmod = os.chmod
        os.chmod(root, 0o755)


class _Page:
    robot_ip = "10.0.0.6"

    def __init__(self):
        self.route = "#/runs/abc/summary"
        self._page = self

    async def open(self):
        self._page = self

    async def evaluate(self, _js):
        return self.route

    async def wait_for_function(self, *_a, **_k):
        if not self.route.startswith("#/dashboard"):
            raise TimeoutError

    async def close(self):
        self._page = None


def test_dashboard_agent_failures_back_off(_tmp: Path) -> None:
    page = _Page()
    calls = []
    sleeps = []

    async def dashboard_agent(_ip):
        calls.append(1)
        if len(calls) <= 9:
            raise RuntimeError("chmod: changing permissions of '.agents': Operation not permitted")
        page.route = "#/dashboard"

    async def sleep(s):
        sleeps.append(s)

    real_agent, real_sleep, real_disconnect = page_mod.agent_runner.dashboard_agent, page_mod.asyncio.sleep, page_mod._disconnect
    page_mod.agent_runner.dashboard_agent = dashboard_agent
    page_mod.asyncio.sleep = sleep
    page_mod._disconnect = lambda p: real_sleep(0)
    try:
        asyncio.run(page_mod.ensure_dashboard(page))
    finally:
        page_mod.agent_runner.dashboard_agent = real_agent
        page_mod.asyncio.sleep = real_sleep
        page_mod._disconnect = real_disconnect
    assert sleeps == [5, 10, 20, 40, 80, 160, 320, 600, 600, page_mod.STABLE_S], sleeps
    assert len(calls) == 10


def test_failed_agent_records_why(tmp: Path) -> None:
    state = tmp / "state"
    os.environ["ABR_STATE_DIR"] = str(state)
    abr_runner.init(state)

    async def go():
        async with activity.recorded("dashboard", "10.0.0.6", trigger="driver") as rec:
            activity.note_detail(rec["id"], "The")
            raise RuntimeError("chmod: changing permissions of '.agents': Operation not permitted")

    try:
        asyncio.run(go())
    except RuntimeError:
        pass
    with sqlite3.connect(state / "registry.db") as con:
        status, detail = con.execute("SELECT status, detail FROM agent_invocations").fetchone()
    assert status == "failed"
    assert detail == "RuntimeError: chmod: changing permissions of '.agents': Operation not permitted", detail


def main():
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d).resolve()
        for name, fn in list(globals().items()):
            if name.startswith("test_"):
                fn(tmp)
                print("ok", name)
    print("ok")


if __name__ == "__main__":
    main()
