"""Orchestrator sandbox. Writable root is a scratch dir; evidence is read-only."""

from pathlib import Path

from agents.sandbox import Manifest, SandboxPathGrant
from agents.sandbox.capabilities import Filesystem, Shell, Skills
from agents.sandbox.entries import LocalDir
from agents.sandbox.manifest import Environment
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient

_REPO = Path(__file__).resolve().parents[1]


def _ro(path: Path) -> SandboxPathGrant:
    return SandboxPathGrant(path=path.resolve().as_posix(), read_only=True)


def build_manifest(scratch: Path, logs: Path, runs: Path) -> Manifest:
    scratch.mkdir(parents=True, exist_ok=True)
    tmp = scratch / ".tmp"
    tmp.mkdir(exist_ok=True)
    grants = [
        _ro(logs),
        _ro(runs),
        _ro(_REPO / "sandbox" / "summaries"),
        _ro(Path(__file__).resolve().parent / "context"),
    ]
    skills = _REPO / "sandbox" / "skills"
    if skills.is_dir():
        grants.append(_ro(skills))
    tmp_path = tmp.resolve().as_posix()
    return Manifest(
        root=scratch.resolve().as_posix(),
        extra_path_grants=tuple(grants),
        environment=Environment(value={"TMPDIR": tmp_path, "TMP": tmp_path, "TEMP": tmp_path}),
    )


def capabilities():
    caps = [Filesystem(), Shell()]
    skills = _REPO / "sandbox" / "skills"
    if skills.is_dir():
        caps.append(Skills(from_=LocalDir(src=skills)))
    return caps


def client() -> UnixLocalSandboxClient:
    # When Docker is installed later, DockerSandboxClientOptions(..., network_mode="none") is the isolation switch; CPU and memory caps are not SDK arguments.
    return UnixLocalSandboxClient()


async def stop_session(session) -> None:
    """Close a sandbox session. Safe when it is already stopped.

    agents 0.21.1: SandboxSession.aclose() persists (stop), tears down
    (shutdown), and closes dependencies. __aexit__ calls aclose. stop()
    only snapshots the workspace.
    """
    if session is None:
        return
    closer = getattr(session, "aclose", None)
    if not callable(closer):
        return
    try:
        await closer()
    except Exception:
        return
