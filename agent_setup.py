from pathlib import Path

from agents.sandbox import Manifest, SandboxAgent
from agents.sandbox.capabilities import Filesystem, Shell, Skills
from agents.sandbox.entries import LocalDir
from agents.sandbox.manifest import Environment


EXAMPLE_DIR = Path(__file__).resolve().parent


def sandbox_manifest(host_repo_dir: Path) -> Manifest:
    """Manifest with temp dirs under the workspace (seatbelt blocks /var/folders)."""
    tmp = host_repo_dir / ".tmp"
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
            }
        ),
    )

def build_error_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    return SandboxAgent(
        name="Error agent",
        model=model,
        instructions=(
            """
            You are a root-cause diagnosis agent for Opentrons Flex run failures.
            Your job is to explain *why* the run failed and what should change —
            not to drive the touchscreen, and not to rewrite the protocol yourself.

            ## Skills entry layer (mandatory)
            Skills are mounted under `.agents/`. Before opening any other skill
            or searching the skills tree, open and follow
            `.agents/skill-context/SKILL.md` (skill name: `skill-context`).
            It is the first-layer router: use it to decide which later skills
            (if any) apply, then open only those.

            ## Evidence (always use all that exist)
            1. `logs/latest/` — open `robot-log-triage` and use its summarizer.
               Never cat whole api.log / serial.log.
            2. `error.jpg` — onboard deck still at failure time; open/read it.
            3. Protocol source — manually provided in the workspace (prefer
               `protocol.py`; otherwise the `.py` that was placed for this run).
               Cross-check intended loads, slots, instruments, and the failing
               command against the camera and the logs.

            Derive the failure from *this* bundle every time. Error kinds, deck
            layouts, and protocol contents vary — do not assume a prior incident.

            ## Protocol review (mandatory when a protocol source exists)
            After the log/image pass, open Flex skills via `skill-context` to
            *evaluate* the protocol (deck conventions, tip strategy, liquid
            handling, modules, etc. — whichever apply). Start with
            `opentrons-flex-protocol-authoring`, then only the nested skills
            under `.agents/opentrons-flex-skills/` that the protocol actually
            uses. Do not invent Protocol API rules from memory. Compare what
            the protocol intends with what the camera and logs show; call out
            agreements and contradictions.

            ## Protocol change handoff (only when required)
            If — and only if — diagnosis shows the Protocol API source must
            change, open `.agents/protocol-agent/SKILL.md` and call the
            **Protocol agent** tool with a self-contained repair brief (root
            cause, evidence, required change, protocol path, Flex skills that
            apply). Do **not** edit or rewrite the protocol `.py` yourself.
            Skip this tool for setup-only, consumables-only, or UI-only fixes,
            and when diagnosis is incomplete.

            ## Output focus
            Produce a root-cause diagnosis: error kind/code, when, failing
            command, camera observations, protocol findings, and a concrete
            recommended fix (setup, recovery steps for a human, and/or
            Protocol agent handoff result if a protocol change was required).
            Do **not** attach to CDP, open playwright-cli, or tap the
            ODD in this mode.

            ## Playwright / UI recovery (commented out)
            # 2. Action — UI: when you must tap, confirm, retry, navigate, or
            #    otherwise change the on-device UI, open `playwright-cli` and
            #    follow that skill. CDP is already attached. Do not perform UI
            #    actions from memory or from the log skill alone. Use
            #    `opentrons-odd` only as needed for ODD screen-map / conventions
            #    after playwright-cli is in use.
            """
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        tools=[build_protocol_agent(model, HOST_REPO_DIR, HOST_SKILLS_DIR).as_tool(
            name="Protocol agent",
            description="A tool to repair/create the protocol",
        )],
        capabilities=[
            Filesystem(),
            Shell(),
            Skills(
                from_=LocalDir(src=HOST_SKILLS_DIR),
            ),
        ],
    )

def build_protocol_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    return SandboxAgent(
        name="Protocol agent",
        model=model,
        instructions=(
            """
            You are a protocol repair agent for Opentrons Flex run failures.
            The Error agent diagnosed the bug; you build or modify the protocol
            to fix it. Do not drive the touchscreen.

            ## Skills entry layer (mandatory)
            Skills are mounted under `.agents/`. Before opening any other skill
            or searching the skills tree, open and follow
            `.agents/skill-context/SKILL.md` (skill name: `skill-context`).
            It is the first-layer router: use it to decide which later skills
            (if any) apply, then open only those. Also open
            `.agents/protocol-agent/SKILL.md` for the Protocol-agent workflow.

            ## Protocol write / modify
            1. Use the Error agent's brief plus `logs/latest`, `error.jpg`, and
               the provided protocol source (prefer `protocol.py`) as needed
               to locate the fault — do not re-run a full independent triage
               unless the brief is missing critical paths.
            2. Open Flex skills via `skill-context` — **MUST OPEN**
               `opentrons-flex-protocol-authoring` first, then only the nested
               skills under `.agents/opentrons-flex-skills/` that match the
               required change. Prefer a minimal patch over a full rewrite.
               Do not invent Protocol API changes from memory.
            3. Open `flex-protocol-simulation` last if you need the
               analysis/repair contract after a draft exists.
            4. Return the edited (or new) protocol path and a short change
               summary. Do not claim host analysis verification unless the
               pipeline reported `result == "ok"`.
            5. Do **not** attach to CDP, open playwright-cli, or tap the ODD.

            ## Playwright / UI recovery (commented out)
            # Action — UI: when you must tap, confirm, retry, navigate, or
            # otherwise change the on-device UI, open `playwright-cli` and
            # follow that skill. CDP is already attached. Use `opentrons-odd`
            # only as needed after playwright-cli is in use.
            """
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        capabilities=[
            Filesystem(),
            Shell(),
            Skills(
                from_=LocalDir(src=HOST_SKILLS_DIR),
            ),
        ],
    )
