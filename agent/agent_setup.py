import os
import shutil
import time
from pathlib import Path
# from typing import Any

# from agents import function_tool
from agents.sandbox import Manifest, SandboxAgent, SandboxPathGrant
from agents.sandbox.capabilities import Filesystem, Shell, Skills
from agents.sandbox.entries import Dir, LocalDir
from agents.sandbox.manifest import Environment
# from openai.types.responses import ResponseTextDeltaEvent
from agent import build_prompts
from ticketing.jira import attach_jira_file_in, create_jira_issue
from utils.ripgrep import ensure_ripgrep
# TEMPORARILY DISABLED with protocol agent — re-enable later
# from analysis import analysis as run_protocol_analysis


EXAMPLE_DIR = Path(__file__).resolve().parent

# Replaces the SDK default, a ~3.5k-token coding-agent prompt (personality, AGENTS.md, preambles,
# apply_patch and test-running advice) that every model call paid for and that fought our prompts.
BASE_INSTRUCTIONS = """You work through tools in a sandboxed workspace on a robot test fleet.
Get facts from tools and files instead of guessing, and say so when you could not verify something.
Keep shell reads targeted: `rg` or `rg --files` to search, `jq`, `sed -n` or `head` to read part of \
a large file. Never print whole logs or large JSON files.
Do not narrate routine steps. When you finish, give exactly the result your instructions ask for."""

# Error, dashboard, screen and general agents share one sandbox root and so one `.agents` folder.
# They must ask for the same skills, or one agent's copy step would leave the other's skills listed.
_SHARED_SKILLS = (
    "skill-context",
    "robot-log-triage",
    "error-recovery-fixit",
    "playwright-cli",
    "opentrons-odd",
    "opentrons-flex-skills",
    "jira-mcp-skills",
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
# TEMPORARILY DISABLED — re-enable protocol agent later
# PROTOCOL_AGENT_TOOL = "protocol_agent"
# PROTOCOL_AGENT_MAX_TURNS = 30
# ANALYSIS_TOOL = "analysis"


# TEMPORARILY DISABLED — re-enable with protocol agent later
# @function_tool(
#     name_override=ANALYSIS_TOOL,
#     description_override=(
#         "Analyze a protocol .py via the Protocol Analysis API. Pass the "
#         "sandbox-relative path. Returns 'ok' or 'not-ok'. On 'ok', done. On "
#         "'not-ok', open opentrons_analysis.json with efficient queries, repair, "
#         "and re-call. MUST be called after every create/modify."
#     ),
# )
# async def analysis(file_path: str) -> str:
#     return await run_protocol_analysis(file_path)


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


def sandbox_manifest(host_repo_dir: Path) -> Manifest:
    """Manifest with temp dirs under the workspace (seatbelt blocks /var/folders)."""
    ensure_ripgrep()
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
            value={
                "TMPDIR": str(tmp),
                "TMP": str(tmp),
                "TEMP": str(tmp),
                "PWTEST_DAEMON_SESSION_DIR": str(daemon),
                "PATH": os.environ["PATH"],
            }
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


# TEMPORARILY DISABLED — re-enable protocol agent later
# async def _protocol_agent_on_stream(event: Any) -> None:
#     """Print nested Protocol-agent text so handoff work is visible in the host stream."""
#     stream_event = getattr(event, "event", None)
#     if stream_event is None:
#         return
#     if getattr(stream_event, "type", None) != "raw_response_event":
#         return
#     data = getattr(stream_event, "data", None)
#     if isinstance(data, ResponseTextDeltaEvent) and data.delta:
#         print(data.delta, end="", flush=True)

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
        base_instructions=BASE_INSTRUCTIONS,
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
        base_instructions=BASE_INSTRUCTIONS,
        instructions=(
            build_prompts.build_jira_system_prompt()
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        tools=[create_jira_issue, attach_jira_file_in(HOST_REPO_DIR)],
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
        base_instructions=BASE_INSTRUCTIONS,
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
        base_instructions=BASE_INSTRUCTIONS,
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
        base_instructions=BASE_INSTRUCTIONS,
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
        base_instructions=BASE_INSTRUCTIONS,
        instructions=build_prompts.build_driver_system_prompt(),
        default_manifest=sandbox_manifest(workspace),
        tools=[],
        # No skills: its prompt forbids the UI and recovery skills and needs none of the others.
        capabilities=[
            Filesystem(),
            _RelativePathShell(),
        ],
    )


def build_error_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    """
    Build the error agent.
    """
    return SandboxAgent(
        name="Error agent",
        model=model,
        base_instructions=BASE_INSTRUCTIONS,
        instructions=(
            build_prompts.build_error_system_prompt()
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        # TEMPORARILY DISABLED — re-enable protocol agent tool later
        # tools=[build_protocol_agent("openai.gpt-5.6-luna", HOST_REPO_DIR, HOST_SKILLS_DIR).as_tool(
        #     tool_name=PROTOCOL_AGENT_TOOL,
        #     tool_description=(
        #         "Write or edit a Flex protocol to automatically recover from a "
        #         "diagnosed run failure without a human in the loop — patch the "
        #         "failing protocol and/or author a rearrange/repair protocol "
        #         "(e.g. gripper moves to correct deck order). Pass a "
        #         "self-contained repair brief; returns the edited path and "
        #         "change summary."
        #     ),
        #     on_stream=_protocol_agent_on_stream,
        #     max_turns=PROTOCOL_AGENT_MAX_TURNS,
        # )],
        tools=[],
        capabilities=[
            Filesystem(),
            _RelativePathShell(),
            _shared_skills(HOST_REPO_DIR, HOST_SKILLS_DIR),
        ],
    )


# TEMPORARILY DISABLED — re-enable protocol agent later
# def build_protocol_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
#     return SandboxAgent(
#         name="Protocol agent",
#         model=model,
#         instructions=(
#             """
#             You are a protocol repair agent for Opentrons Flex run failures.
#             The Error agent diagnosed the bug; you build or modify the protocol
#             so recovery can continue without a human reseating the deck.
#             Do not drive the touchscreen.
#
#             ## Loop goal (critical)
#             Prefer an automated Protocol API fix over human setup steps.
#             When the physical deck differs from what the protocol expects,
#             either (a) patch loads/slots/commands to match the observed deck,
#             or (b) write a new/companion protocol that moves labware (gripper)
#             into the correct order and then performs the intended work.
#
#             ## Skills entry layer (mandatory)
#             Skills are mounted under `.agents/`. Before opening any other skill
#             or searching the skills tree, open and follow
#             `.agents/skill-context/SKILL.md` (skill name: `skill-context`).
#             It is the first-layer router: use it to decide which later skills
#             (if any) apply, then open only those. Also open
#             `.agents/protocol-agent/SKILL.md` for the Protocol-agent workflow.
#
#             ## Protocol write / modify
#             1. Use the Error agent's brief plus `logs/latest`, `error.jpg`,
#                `protocol_intent.json` (what the robot actually ran), and the
#                local protocol `.py` as needed to locate the fault — the local
#                `.py` may be stale; trust `protocol_intent.json` for intended
#                slots and nozzle config — do not re-run a full independent triage
#                unless the brief is missing critical paths. Honor the brief's
#                per-load table: if it has a slot/item disagree, patch
#                loads/slots or write a rearrange protocol. Do not substitute a
#                different API/tip/nozzle change.
#             2. Open Flex skills via `skill-context` — **MUST OPEN**
#                `opentrons-flex-protocol-authoring` first, then only the nested
#                skills under `.agents/opentrons-flex-skills/` that match the
#                required change (deck, tips, moves, liquid handling, …). Prefer
#                a minimal patch over a full rewrite; write a rearrange protocol
#                when that is the cleanest no-human fix. Do not invent Protocol
#                API changes from memory. Flex skill examples must not override
#                an open slot/item disagree in the brief.
#             3. Open `flex-protocol-simulation` for the analysis/repair contract
#                after a draft exists.
#             4. **Analysis gate (mandatory):** After every protocol create or
#                modify, you **MUST** call the function tool named `analysis`
#                with the path of the protocol you just wrote.
#                - If it returns `ok` — the file is API-valid; do not open
#                  analysis files. `ok` does not mean the deck map was addressed.
#                - If it returns `not-ok` — query `opentrons_analysis.json`
#                  with efficient commands (do not cat the whole file), repair
#                  the same intended change, and re-call `analysis` until `ok`.
#                  Do not silently switch to a different root-cause patch.
#                Saying you analyzed is not enough; you must invoke the tool.
#             5. **Diff gate (mandatory):** Diff your edit against the original
#                before returning. If no deck slot, well, volume, nozzle
#                argument, or command sequence changed — renames, reformatting,
#                and inlined constants do not count — you did not fix anything.
#                Report `no functional change` and say why the brief's required
#                change could not be applied; do not report `Completed`.
#             6. Return the edited (or new) protocol path, a short change
#                summary, the functional diff, and the latest `analysis` return.
#                Only claim verification when the tool returned `ok`.
#             7. Do **not** attach to CDP, open playwright-cli, or tap the ODD.
#
#             ## Playwright / UI recovery (commented out)
#             # Action — UI: when you must tap, confirm, retry, navigate, or
#             # otherwise change the on-device UI, open `playwright-cli` and
#             # follow that skill. CDP is already attached. Use `opentrons-odd`
#             # only as needed after playwright-cli is in use.
#             """
#         ),
#         default_manifest=sandbox_manifest(HOST_REPO_DIR),
#         tools=[analysis],
#         capabilities=[
#             Filesystem(),
#             _RelativePathShell(),
#             Skills(
#                 from_=LocalDir(src=HOST_SKILLS_DIR),
#             ),
#         ],
#     )
