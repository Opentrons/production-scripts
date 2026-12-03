"""Orchestrator sandbox. Writable root is a scratch dir; evidence is read-only."""

import logging
import os
from pathlib import Path

from agents.sandbox import Manifest, SandboxPathGrant
from agents.sandbox.capabilities import Skills
from agents.sandbox.entries import LocalDir
from agents.sandbox.manifest import Environment
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient

from abr_runner.runner import _repo
from agent.agent_setup import _RelativePathShell, claim_skills_dir, prune_skills, sandbox_env
from utils.ripgrep import ensure_ripgrep

logger = logging.getLogger(__name__)

_REPO = Path(__file__).resolve().parents[1]
# The SDK lists only the top-level folders of the skills source, so the orchestrator gets its own
# group as the source. The other agents' skills would otherwise be listed with "MUST OPEN".
SKILLS = _REPO / "sandbox" / "skills" / "abr-orchestrator-skills"
TRIAGE = _REPO / "sandbox" / "skills" / "robot-log-triage"


def _skills_dir() -> Path:
    candidate = _repo() / "sandbox" / "skills" / "abr-orchestrator-skills"
    return candidate if candidate.is_dir() else SKILLS


def _triage_dir() -> Path:
    candidate = _repo() / "sandbox" / "skills" / "robot-log-triage"
    return candidate if candidate.is_dir() else TRIAGE


def _context_dir() -> Path:
    candidate = _repo() / "abr_orchestrator" / "context"
    return candidate if candidate.is_dir() else Path(__file__).resolve().parent / "context"


def _ro(path: Path) -> SandboxPathGrant:
    return SandboxPathGrant(path=path.resolve().as_posix(), read_only=True)


class _ReadShell(_RelativePathShell):
    """exec_command only. write_stdin feeds interactive sessions, and every read here finishes on its own."""

    def tools(self):
        return [tool for tool in super().tools() if getattr(tool, "name", None) != "write_stdin"]


def build_manifest(scratch: Path, logs: Path, runs: Path) -> Manifest:
    repo = _repo()
    skills = _skills_dir()
    triage = _triage_dir()
    bin_dir = repo / "sandbox" / "bin"
    try:
        ensure_ripgrep(bin_dir=bin_dir)
    except Exception as exc:
        logger.warning("ripgrep is unavailable; sandbox search may fail: %s", exc)
    scratch.mkdir(parents=True, exist_ok=True)
    claim_skills_dir(scratch)
    prune_skills(scratch, {entry.name for entry in skills.iterdir()} if skills.is_dir() else set())
    tmp = scratch / ".tmp"
    tmp.mkdir(exist_ok=True)
    grants = [
        _ro(logs),
        _ro(runs),
        _ro(repo / "sandbox" / "summaries"),
        _ro(_context_dir()),
        _ro(bin_dir),
    ]
    if triage.is_dir():
        grants.append(_ro(triage))
    tmp_path = tmp.resolve().as_posix()
    return Manifest(
        root=scratch.resolve().as_posix(),
        extra_path_grants=tuple(grants),
        environment=Environment(
            value=sandbox_env(TMPDIR=tmp_path, TMP=tmp_path, TEMP=tmp_path, PATH=os.environ["PATH"])
        ),
    )


def capabilities():
    # No Filesystem: its apply_patch and view_image have nothing to act on in a read-only scratch sandbox.
    caps = [_ReadShell()]
    skills = _skills_dir()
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
