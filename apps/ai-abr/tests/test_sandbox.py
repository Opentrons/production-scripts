"""python tests/test_sandbox.py"""

import asyncio
import io
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.sandbox.capabilities import Skills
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


def main():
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

    print("docker network test skipped")
    print("ok")


if __name__ == "__main__":
    main()
