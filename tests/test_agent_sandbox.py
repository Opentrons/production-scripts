"""Robot-agent bubblewrap jail. Linux with bwrap only; run as the service user (abr):

    .venv/bin/python tests/test_agent_sandbox.py
"""

import asyncio
import os
import pwd
import shlex
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.sandbox.capabilities.tools import ExecCommandArgs

from agent.agent_setup import RobotSandboxClient, _RelativePathShell, keep_open, sandbox_manifest

# Forks and exits like `playwright-cli attach`; the child serves a socket in the daemon dir.
DAEMON = (
    "import os,socket,sys; s=socket.socket(socket.AF_UNIX); s.bind(sys.argv[1]); s.listen(); "
    "os.fork() and os._exit(0); [s.accept()[0].close() for _ in iter(int, 1)]"
)
CONNECT = "import socket,sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 3)"
CONNECT_UNIX = "import socket,sys; socket.socket(socket.AF_UNIX).connect(sys.argv[1])"
SAME_CMDLINE = "import sys; sys.exit(open(f'/proc/{sys.argv[1]}/cmdline','rb').read() != bytes.fromhex(sys.argv[2]))"


async def _session(root: Path):
    session = await RobotSandboxClient().create(manifest=sandbox_manifest(root))
    await session.start()
    return session


async def _exec_in_sandbox_root(script: str) -> str:
    """Error, dashboard, screen and general agents use sandbox/ itself as their root."""
    result = await (await _session(ROOT / "sandbox")).exec(script)
    return (result.stdout + result.stderr).decode()


async def _exec(root: Path, script: str) -> str:
    session = await _session(root)
    q = shlex.quote
    daemon = await keep_open(session, f'python3 -c {q(DAEMON)} "$PWTEST_DAEMON_SESSION_DIR/t.sock"')
    try:
        shell = _RelativePathShell()
        shell.bind(session)
        shell.bind_run_as(None)
        tool = next(t for t in shell.tools() if t.name == "exec_command")
        return await tool.run(ExecCommandArgs(cmd=script, yield_time_ms=30_000))
    finally:
        daemon.kill()
        await daemon.wait()


def test_keep_open_timeout():
    """A hung attach must not block the agent forever. Runs on macOS (Seatbelt) too."""
    if sys.platform == "linux" and not shutil.which("bwrap"):
        raise unittest.SkipTest("needs bwrap")

    async def hang():
        session = await _session(ROOT / "sandbox")
        try:
            await keep_open(session, "echo stuck >&2; sleep 600", timeout=1)
        except RuntimeError as e:
            return str(e)

    message = asyncio.run(hang())
    assert message and "timed out after 1s" in message and "stuck" in message, message


def test_jail():
    if sys.platform != "linux" or not shutil.which("bwrap"):
        raise unittest.SkipTest("needs Linux and bwrap")
    me = pwd.getpwuid(os.getuid())
    home = Path(me.pw_dir)
    state = Path(os.environ.get("ABR_STATE_DIR") or home / ".local/share/abr")
    secrets = [ROOT / ".env", *(ROOT / "database").glob("chats.db*"), *state.glob("*.db*"), *(home / ".ssh").glob("*")]
    cmdline = Path(f"/proc/{os.getpid()}/cmdline").read_bytes().hex()

    with tempfile.TemporaryDirectory() as raw, socket.create_server(("127.0.0.1", 0)) as listener:
        root = Path(raw)
        q = shlex.quote
        lines = [
            f'[ "$(id -un)" = {q(me.pw_name)} ] || echo "FAIL:runs as $(id -un)"',
            f'[ "$HOME" = {q(str(root))} ] || echo "FAIL:HOME=$HOME"',
            "echo ok > jail-probe && [ \"$(cat jail-probe)\" = ok ] || echo FAIL:workspace-not-writable",
            f"touch {q(str(ROOT / 'agent' / '.jail-probe'))} 2>/dev/null && rm {q(str(ROOT / 'agent' / '.jail-probe'))} && echo FAIL:repo-writable",
            f"python3 -c {q(CONNECT)} 127.0.0.1 {listener.getsockname()[1]} || echo FAIL:no-network",
            f'python3 -c {q(CONNECT_UNIX)} "$PWTEST_DAEMON_SESSION_DIR/t.sock" || echo FAIL:daemon-unreachable',
            f"python3 -c {q(SAME_CMDLINE)} {os.getpid()} {cmdline} 2>/dev/null && echo FAIL:server-process-visible",
        ]
        lines += [f"[ -s {q(str(p))} ] && echo {q(f'FAIL:read {p}')}" for p in secrets if p.is_file()]
        lines.append("echo DONE")
        out = asyncio.run(_exec(root, "\n".join(lines)))
        assert "DONE" in out and "FAIL:" not in out, out
        assert (root / "jail-probe").read_text() == "ok\n", out

    sandbox_lines = ["touch .jail-probe && rm .jail-probe || echo FAIL:sandbox-root-not-writable"]
    sandbox_lines += [
        f"touch {q(str(d / '.jail-probe'))} 2>/dev/null && rm {q(str(d / '.jail-probe'))} && echo {q(f'FAIL:{d.name} writable')}"
        for d in (ROOT / "sandbox" / "bin", ROOT / "sandbox" / "skills")
        if d.is_dir()
    ]
    sandbox_lines.append("echo DONE")
    out = asyncio.run(_exec_in_sandbox_root("\n".join(sandbox_lines)))
    assert "DONE" in out and "FAIL:" not in out, out


if __name__ == "__main__":
    skipped = False
    for test in (test_keep_open_timeout, test_jail):
        try:
            test()
        except unittest.SkipTest as e:
            print(f"{test.__name__} skipped: {e}")
            skipped = True
    if not skipped:
        print("ok")
