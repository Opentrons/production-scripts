import asyncio
import contextlib
import logging
import os
import pwd
import re
import shutil
import signal
import sys
import time
from datetime import date
from pathlib import Path

from agents import Agent, ModelSettings
from agents.sandbox import Manifest, SandboxAgent, SandboxPathGrant
from agents.sandbox.capabilities import Filesystem, Shell, Skills
from agents.sandbox.entries import Dir, LocalDir
from agents.sandbox.manifest import Environment
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient, UnixLocalSandboxSession
from agent import build_prompts
from ticketing.jira import (
    attach_jira_file_in,
    comment_seen_again,
    create_jira_issue,
    search_similar_issues,
)
from utils.ripgrep import ensure_ripgrep

logger = logging.getLogger(__name__)

EXAMPLE_DIR = Path(__file__).resolve().parent

# Replaces the SDK default, a ~3.5k-token coding-agent prompt (personality, AGENTS.md, preambles,
# apply_patch and test-running advice) that every model call paid for and that fought our prompts.
BASE_INSTRUCTIONS = """You work through tools in a sandboxed workspace on a robot test fleet.
Get facts from tools and files instead of guessing, and say so when you could not verify something.
Keep shell reads targeted: `rg` or `rg --files` to search, `jq`, `sed -n` or `head` to read part of \
a large file. Never print whole logs or large JSON files.
Do not narrate routine steps. When you finish, give exactly the result your instructions ask for."""


def base_instructions() -> str:
    """BASE_INSTRUCTIONS plus today's calendar date, evaluated at each agent build."""
    today = date.today().strftime("%A, %Y-%m-%d")
    return f"{BASE_INSTRUCTIONS}\nToday's date is {today}."

# Error, dashboard, screen and general agents share one sandbox root and so one `.agents` folder.
# They must ask for the same skills, or one agent's copy step would leave the other's skills listed.
_SHARED_SKILLS = (
    "skill-context",
    "robot-log-triage",
    "error-recovery-fixit",
    "playwright-cli",
    "opentrons-odd",
    "opentrons-flex-skills",
)


def _skills(src: Path, *names: str) -> Skills:
    return Skills(from_=Dir(children={name: LocalDir(src=src / name) for name in names if (src / name).is_dir()}))


def prune_skills(root: Path, keep) -> None:
    """Drop `<root>/.agents` entries not in keep. The SDK merges into `.agents` and lists what it finds."""
    agents = root / ".agents"
    if not agents.is_dir():
        return
    for entry in agents.iterdir():
        if entry.name in keep:
            continue
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)


def _shared_skills(root: Path, src: Path) -> Skills:
    prune_skills(root, _SHARED_SKILLS)
    return _skills(src, *_SHARED_SKILLS)


def claim_skills_dir(root: Path) -> None:
    """Make sure this user can chmod ``<root>/.agents``; otherwise move it aside.

    The SDK copies the skills there and chmods the folder on every session start, and
    only the owner may chmod. After a ``chown -R`` of the install, or a hand run as
    another user, every agent would fail before its first turn.
    """
    agents = root / ".agents"
    try:
        os.chmod(agents, agents.stat().st_mode)
        return
    except FileNotFoundError:
        return
    except PermissionError:
        pass
    owner = agents.stat().st_uid
    stale = root / f".agents-stale-{owner}-{time.time_ns()}"
    try:
        agents.rename(stale)
    except FileNotFoundError:
        return  # another agent moved it first
    except OSError as e:
        raise RuntimeError(
            f"{agents} belongs to uid {owner} and uid {os.getuid()} cannot chmod or move it ({e}). "
            f"Fix with: sudo chown -R {os.getuid()} {agents}"
        ) from e
    print(f"{agents} belonged to uid {owner}; moved it to {stale.name} so the skills are copied again", flush=True)


# The local sandbox starts every shell from a copy of this process's environment. Credentials are
# blanked there: agents read untrusted robot logs and have network access. Host tools keep them.
_SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|CREDENTIALS?)$|^AWS_", re.IGNORECASE)


def sandbox_env(**values: str) -> dict[str, str]:
    env = {name: "" for name in os.environ if _SECRET_NAME.search(name)}
    env.update(values)
    return env


def sandbox_manifest(host_repo_dir: Path) -> Manifest:
    """Manifest with temp dirs under the workspace (seatbelt blocks /var/folders)."""
    try:
        ensure_ripgrep()
    except Exception as exc:
        logger.warning("ripgrep is unavailable; sandbox search may fail: %s", exc)
    claim_skills_dir(host_repo_dir)
    tmp = host_repo_dir / ".tmp"
    if tmp.exists() and not os.access(tmp, os.W_OK | os.X_OK) or (
        (tmp / "pw-daemon").exists() and not os.access(tmp / "pw-daemon", os.W_OK | os.X_OK)
    ):
        # Left behind by another user (for example a hand run as admin); playwright-cli
        # would fail with EACCES creating its daemon dir. Use one this user owns.
        tmp = host_repo_dir / f".tmp-{os.getuid()}"
    daemon = tmp / "pw-daemon"
    tmp.mkdir(parents=True, exist_ok=True)
    daemon.mkdir(parents=True, exist_ok=True)
    return Manifest(
        root=str(host_repo_dir),
        environment=Environment(
            value=sandbox_env(
                TMPDIR=str(tmp),
                TMP=str(tmp),
                TEMP=str(tmp),
                PWTEST_DAEMON_SESSION_DIR=str(daemon),
                PATH=os.environ["PATH"],
            )
        ),
        extra_path_grants=(
            SandboxPathGrant(
                path="/private/etc/ssl",
                read_only=True,
                description="LibreSSL/curl openssl.cnf for outbound HTTP(S)",
            ),
            SandboxPathGrant(
                path="/etc/ssl",
                read_only=True,
                description="SSL certs/config alias used by some clients",
            ),
        ),
    )


_REPO = EXAMPLE_DIR.parent
# ponytail: denylist. ~, the state dir, /tmp and these are hidden; any other secret file on the host is
# readable until added here. Upgrade path: --tmpfs / and bind back only the dirs the agents use.
_SECRET_FILES = (_REPO / ".env",)
_SECRET_DIRS = (_REPO / "database",)  # chats.db and its -wal/-shm
# Inside the `sandbox/` root but trusted: rg is first on the host PATH, skills also feed the orchestrator.
_READ_ONLY_DIRS = (_REPO / "sandbox" / "bin", _REPO / "sandbox" / "skills")


def _jail(root: Path, path_env: str) -> list[str]:
    """bwrap prefix: host read-only, `root` writable, network shared, secrets and other processes hidden."""
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    state = Path(os.environ.get("ABR_STATE_DIR") or home / ".local/share/abr")
    argv = ["bwrap", "--die-with-parent", "--unshare-pid", "--ro-bind", "/", "/", "--dev", "/dev",
            "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", str(home)]
    # CLIs installed under ~ (npm prefix, nvm, venv): bring back bin/ and its sibling lib/, not all of ~.
    for entry in path_env.split(os.pathsep):
        bin_dir = Path(entry)
        if home in bin_dir.parents:
            argv += [arg for d in (bin_dir, bin_dir.parent / "lib") if d.is_dir() for arg in ("--ro-bind", str(d), str(d))]
    argv += [arg for d in (state, *_SECRET_DIRS) if d.is_dir() for arg in ("--tmpfs", str(d))]
    argv += ["--bind", str(root), str(root)]
    argv += [arg for d in _READ_ONLY_DIRS if d.is_dir() for arg in ("--ro-bind", str(d), str(d))]
    argv += [arg for f in _SECRET_FILES if f.exists() for arg in ("--ro-bind", "/dev/null", str(f))]
    return [*argv, "--"]


class _JailedSession(UnixLocalSandboxSession):
    def _confined_exec_command(self, *, command_parts, workspace_root, env):
        if sys.platform != "linux":
            return super()._confined_exec_command(command_parts=command_parts, workspace_root=workspace_root, env=env)
        return [*_jail(workspace_root, env.get("PATH", "")), *command_parts]


class RobotSandboxClient(UnixLocalSandboxClient):
    """UnixLocal for robot agents. On Linux every exec runs in a bubblewrap jail; macOS keeps Seatbelt."""

    async def create(self, **kwargs):
        if sys.platform == "linux" and not shutil.which("bwrap"):
            raise RuntimeError("bwrap not found: robot agents would run unconfined. Install bubblewrap.")
        session = await super().create(**kwargs)
        session._inner.__class__ = _JailedSession
        return session


async def keep_open(session, script: str, timeout: float = 120) -> asyncio.subprocess.Process:
    """Run `script` in the sandbox and keep its jail, and anything it started, alive until the result is killed.

    The jail's pid namespace ends when its first process exits, so a daemon started by a plain exec
    (playwright-cli attach) would die with it. `timeout` bounds the script; attach gives up on its own
    after Playwright's 30 s CDP connect timeout, so 120 s only catches a hung CLI.
    """
    inner = session._inner
    env, cwd = await inner._resolved_exec_context()
    root = Path(cwd).resolve()
    process_cwd, parts = inner._shell_workspace_process_context(
        command_parts=["sh", "-c", f"{script} >&2 && echo ready && exec sleep 2147483647"],
        workspace_root=root,
        cwd=cwd,
    )
    proc = await asyncio.create_subprocess_exec(
        *inner._confined_exec_command(command_parts=parts, workspace_root=root, env=env),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=process_cwd,
        env=env,
        start_new_session=True,
    )
    try:
        ready = await asyncio.wait_for(proc.stdout.readline(), timeout)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        ready = b""
    if ready != b"ready\n":
        _, err = await proc.communicate()
        why = f"timed out after {timeout:g}s" if proc.returncode == -signal.SIGKILL else f"exit {proc.returncode}"
        raise RuntimeError(f"{script!r} failed ({why}): {err.decode(errors='replace').strip()}")
    return proc


class _JiraFilesystem(Filesystem):
    """Filesystem without apply_patch (`custom` tools are rejected by this model)."""

    def tools(self):
        return [t for t in super().tools() if getattr(t, "name", None) != "apply_patch"]


def _relative_workdir(workdir: str | None, session) -> str | None:
    """Keep exec_command workdir inside the sandbox.

    The model often passes the host process cwd (for example ``/home/admin/ai-abr``).
    That path is the repo root, not the sandbox root, and the SDK rejects it with
    ``manifest path must be relative``.
    """
    if workdir is None or not str(workdir).strip():
        return workdir
    raw = str(workdir).strip()
    path = Path(raw)
    if not path.is_absolute():
        return raw
    root = Path(session.state.manifest.root).resolve()
    try:
        relative = path.resolve().relative_to(root)
    except ValueError:
        return "."
    return "." if not relative.parts else relative.as_posix()


class _RelativePathShell(Shell):
    """Shell that refuses absolute host paths as exec_command workdir."""

    def tools(self):
        tools = super().tools()
        for tool in tools:
            if getattr(tool, "name", None) != "exec_command":
                continue
            original_run = tool.run
            session = tool.session

            async def run(args, _original_run=original_run, _session=session):
                args.workdir = _relative_workdir(args.workdir, _session)
                return await _original_run(args)

            tool.run = run
        return tools

    async def instructions(self, manifest):
        base = await super().instructions(manifest)
        note = (
            "exec_command workdir must be relative to the sandbox root "
            "(for example `.` or `.agents/...`). Never pass an absolute host path."
        )
        return f"{base}\n\n{note}" if base else note


def build_summary_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    """
    Build the summary agent.
    """
    return SandboxAgent(
        name="Summary agent",
        model=model,
        base_instructions=base_instructions(),
        instructions=(
            build_prompts.build_summary_system_prompt()
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        tools=[],
        capabilities=[
            Filesystem(),
            _RelativePathShell(),
            _skills(HOST_SKILLS_DIR, "skill-context", "robot-log-triage"),
        ],
    )

def build_jira_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    """
    Build the Jira agent.
    """
    return SandboxAgent(
        name="Jira agent",
        model=model,
        base_instructions=base_instructions(),
        instructions=(
            build_prompts.build_jira_system_prompt()
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        tools=[
            search_similar_issues,
            comment_seen_again,
            create_jira_issue,
            attach_jira_file_in(HOST_REPO_DIR),
        ],
        capabilities=[
            _JiraFilesystem(),
            _RelativePathShell(),
            _skills(HOST_SKILLS_DIR, "robot-log-triage"),
        ],
    )

def build_general_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    """
    Build the general agent.
    """
    return SandboxAgent(
        name="General agent",
        model=model,
        base_instructions=base_instructions(),
        instructions=(
            build_prompts.build_general_system_prompt()
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        tools=[],
        capabilities=[
            Filesystem(),
            _RelativePathShell(),
            _shared_skills(HOST_REPO_DIR, HOST_SKILLS_DIR),
        ],
    )


def build_dashboard_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    """
    Build the dashboard agent.
    """
    return SandboxAgent(
        name="Dashboard agent",
        model=model,
        base_instructions=base_instructions(),
        instructions=(
            build_prompts.build_dashboard_system_prompt()
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        tools=[],
        capabilities=[
            Filesystem(),
            _RelativePathShell(),
            _shared_skills(HOST_REPO_DIR, HOST_SKILLS_DIR),
        ],
    )

def build_screen_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    """
    Build the screen agent: one goal on the display for a driver that is stuck.
    """
    return SandboxAgent(
        name="Screen agent",
        model=model,
        base_instructions=base_instructions(),
        instructions=build_prompts.build_screen_system_prompt(),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        tools=[],
        capabilities=[
            Filesystem(),
            _RelativePathShell(),
            _shared_skills(HOST_REPO_DIR, HOST_SKILLS_DIR),
        ],
    )


def build_driver_agent(model: str, workspace: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    """
    Build the driver agent. Its root is a copy of protocol_runs/ and utils/, never the repo.
    """
    return SandboxAgent(
        name="Driver agent",
        model=model,
        base_instructions=base_instructions(),
        instructions=build_prompts.build_driver_system_prompt(),
        default_manifest=sandbox_manifest(workspace),
        tools=[],
        # No skills: its prompt forbids the UI and recovery skills and needs none of the others.
        capabilities=[
            Filesystem(),
            _RelativePathShell(),
        ],
    )


def build_custom_driver_agent(
    model: str, workspace: Path, HOST_SKILLS_DIR: Path, *, odd: bool, allow_code: bool, tools: list
) -> SandboxAgent[None]:
    """
    Build the custom-driver agent. Its root is a copy of protocol_runs/ and utils/, never the repo.
    With odd it is attached to the touchscreen and gets the skills for it.
    """
    return SandboxAgent(
        name="Custom driver agent",
        model=model,
        base_instructions=base_instructions(),
        instructions=build_prompts.build_custom_driver_system_prompt(odd=odd, allow_code=allow_code),
        default_manifest=sandbox_manifest(workspace),
        tools=tools,
        capabilities=[
            Filesystem(),
            _RelativePathShell(),
            *([_skills(HOST_SKILLS_DIR, "playwright-cli", "opentrons-odd")] if odd else []),
        ],
    )


def build_error_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    """
    Build the error agent.
    """
    return SandboxAgent(
        name="Error agent",
        model=model,
        base_instructions=base_instructions(),
        instructions=(
            build_prompts.build_error_system_prompt()
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        tools=[],
        capabilities=[
            Filesystem(),
            _RelativePathShell(),
            _shared_skills(HOST_REPO_DIR, HOST_SKILLS_DIR),
        ],
    )


def build_release_change_agent(model: str, github_server) -> Agent[None]:
    """Read-only specialist. GitHub MCP is its only tool, so it is not a sandbox agent."""
    return Agent(
        name="Release-change agent",
        model=model,
        instructions=base_instructions() + "\n" + build_prompts.build_release_change_system_prompt(),
        mcp_servers=[github_server],
        model_settings=ModelSettings(reasoning={"effort": "high"}),
    )
