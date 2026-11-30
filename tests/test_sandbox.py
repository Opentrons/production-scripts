"""python tests/test_sandbox.py"""

import asyncio
import io
import os
import pwd
import shlex
import socket
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.sandbox import User
from agents.sandbox.capabilities import Skills
from agents.sandbox.capabilities.tools import ExecCommandArgs
from agents.sandbox.errors import WorkspaceArchiveWriteError

from agent.agent_setup import _RelativePathShell
from abr_orchestrator.sandbox import SKILLS, _ReadShell, build_manifest, capabilities, client


async def _session(scratch: Path, logs: Path, manifest):
    session = await client().create(manifest=manifest)
    await session.start()
    await session.write(Path("byte.bin"), io.BytesIO(b"\x01"))
    assert (scratch / "byte.bin").read_bytes() == b"\x01"
    fixture = "ProtocolCommandFailedError: RunStoppedError: Run was cancelled\n"
    log = logs / "api.log"
    log.write_text(fixture)
    handle = await session.read(log)
    try:
        assert handle.read() == fixture.encode()
    finally:
        handle.close()
    try:
        await session.write(log, io.BytesIO(b"z"))
        raise AssertionError("write into a read-only grant succeeded")
    except WorkspaceArchiveWriteError:
        pass
    assert log.read_text() == fixture


# client() refuses to run unprovisioned off macOS; this test never execs, so any user satisfies the guard.
@mock.patch.dict(os.environ, {"ABR_SANDBOX_USER": os.environ.get("ABR_SANDBOX_USER") or pwd.getpwuid(os.getuid()).pw_name})
def test_manifest_and_session():
    with tempfile.TemporaryDirectory() as raw:
        base = Path(raw)
        scratch, logs, runs = base / "scratch", base / "logs", base / "runs"
        logs.mkdir()
        runs.mkdir()
        secret = base / "vault" / "phase4-secret.txt"
        secret.parent.mkdir()
        secret.write_text("token=nope\n")

        stale = scratch / ".agents"
        (stale / "playwright-cli").mkdir(parents=True)
        (stale / "fleet-status").mkdir()
        manifest = build_manifest(scratch, logs, runs)
        assert sorted(p.name for p in stale.iterdir()) == ["fleet-status"], "other agents' skills are pruned"
        listed = " ".join(
            [manifest.root, *[grant.path for grant in manifest.extra_path_grants]]
        )
        assert manifest.root == scratch.resolve().as_posix()
        assert all(grant.read_only and grant.host_path is None for grant in manifest.extra_path_grants)
        assert secret.resolve().as_posix() not in listed
        assert "/etc/abr" not in listed
        assert not any(grant.path == ROOT.resolve().as_posix() for grant in manifest.extra_path_grants)
        assert str(manifest.environment.value["TMPDIR"]).endswith("/.tmp")

        caps = capabilities()
        assert [type(cap) for cap in caps] == [_ReadShell, Skills]
        assert isinstance(caps[0], _RelativePathShell)
        assert Path(caps[1].from_.src).resolve() == SKILLS.resolve()
        assert "PATH" in manifest.environment.value
        assert any(
            Path(grant.path).resolve() == (ROOT / "sandbox" / "bin").resolve()
            for grant in manifest.extra_path_grants
        )
        asyncio.run(_session(scratch, logs, manifest))


def _sandbox_user() -> str | None:
    name = os.environ.get("ABR_SANDBOX_USER")
    if sys.platform != "linux" or not name:
        return None
    try:
        pwd.getpwnam(name)
    except KeyError:
        return None
    return name


async def _exec_as_sandbox(manifest, user: str, script: str) -> str:
    session = await client().create(manifest=manifest)
    await session.start()
    shell = _ReadShell()
    shell.bind(session)
    shell.bind_run_as(None)
    assert shell.run_as == User(name=user)
    (tool,) = shell.tools()
    return await tool.run(ExecCommandArgs(cmd=script, yield_time_ms=30_000))


def test_privilege_drop():
    """Linux host provisioned per README 'Sandbox isolation'. Run as the service user (abr)."""
    user = _sandbox_user()
    if user is None:
        print("privilege-drop test skipped: needs Linux, ABR_SANDBOX_USER and that user")
        return
    from abr_runner.runner import _state

    with tempfile.TemporaryDirectory() as raw, socket.create_server(("127.0.0.1", 0)) as listener:
        base = Path(raw)
        scratch, logs, runs = base / "scratch", base / "logs", base / "runs"
        for path in (base, scratch, logs, runs, logs / "latest"):
            path.mkdir(exist_ok=True)
            path.chmod(0o755)
        fixture = logs / "latest" / "api.log"
        fixture.write_text("evidence\n")
        fixture.chmod(0o644)
        real = sorted(p for p in (ROOT / "sandbox" / "logs" / "latest").glob("*") if p.is_file())
        manifest = build_manifest(scratch, logs, runs)

        q = shlex.quote
        denied_reads = {".env": ROOT / ".env", "server environ": Path(f"/proc/{os.getpid()}/environ")}
        denied_writes = {
            "tools.py": ROOT / "abr_orchestrator" / "tools.py",
            "orchestrator.db": _state() / "orchestrator.db",
            "~abr": Path.home(),
        }
        targets = {
            "internet": ("1.1.1.1", 443),
            "api": ("127.0.0.1", 8765),
            "loopback listener": ("127.0.0.1", listener.getsockname()[1]),
        }
        connect = "import socket,sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 3)"
        lines = [
            f'[ "$(id -un)" = {q(user)} ] || echo "FAIL:runs as $(id -un)"',
            "python3 -c pass || echo FAIL:no-python3",
            "command -v rg >/dev/null || echo FAIL:rg-not-on-secure_path",
        ]
        lines += [
            f"head -c1 {q(str(p))} >/dev/null 2>&1 && echo {q(f'FAIL:read {name}')}"
            for name, p in denied_reads.items()
            if p.exists()
        ]
        lines += [
            f"[ -w {q(str(p))} ] && echo {q(f'FAIL:write {name}')}"
            for name, p in denied_writes.items()
            if p.exists()
        ]
        lines += [
            f"python3 -c {q(connect)} {host} {port} >/dev/null 2>&1 && echo {q(f'FAIL:connect {name}')}"
            for name, (host, port) in targets.items()
        ]
        lines += [
            f"head -c1 {q(str(p))} >/dev/null 2>&1 || echo {q(f'FAIL:evidence unreadable {p.name}')}"
            for p in [fixture, *real[:1]]
        ]
        lines.append("echo DONE")
        out = asyncio.run(_exec_as_sandbox(manifest, user, "\n".join(lines)))
    assert "DONE" in out and "FAIL:" not in out, out


if __name__ == "__main__":
    test_manifest_and_session()
    test_privilege_drop()
    print("ok")
