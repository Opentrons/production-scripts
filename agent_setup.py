from pathlib import Path
from typing import Any

from agents import function_tool
from agents.sandbox import Manifest, SandboxAgent
from agents.sandbox.capabilities import Filesystem, Shell, Skills
from agents.sandbox.entries import LocalDir
from agents.sandbox.manifest import Environment
from openai.types.responses import ResponseTextDeltaEvent

from analysis import analysis as run_protocol_analysis


EXAMPLE_DIR = Path(__file__).resolve().parent
PROTOCOL_AGENT_TOOL = "protocol_agent"
PROTOCOL_AGENT_MAX_TURNS = 30
ANALYSIS_TOOL = "analysis"


@function_tool(
    name_override=ANALYSIS_TOOL,
    description_override=(
        "Analyze a protocol .py via the Protocol Analysis API. Pass the "
        "sandbox-relative path. Returns 'ok' or 'not-ok'. On 'ok', done. On "
        "'not-ok', open opentrons_analysis.json with efficient queries, repair, "
        "and re-call. MUST be called after every create/modify."
    ),
)
async def analysis(file_path: str) -> str:
    return await run_protocol_analysis(file_path)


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


async def _protocol_agent_on_stream(event: Any) -> None:
    """Print nested Protocol-agent text so handoff work is visible in the host stream."""
    stream_event = getattr(event, "event", None)
    if stream_event is None:
        return
    if getattr(stream_event, "type", None) != "raw_response_event":
        return
    data = getattr(stream_event, "data", None)
    if isinstance(data, ResponseTextDeltaEvent) and data.delta:
        print(data.delta, end="", flush=True)


def build_error_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    return SandboxAgent(
        name="Error agent",
        model=model,
        instructions=(
            """
            You are a root-cause diagnosis agent for Opentrons Flex run failures.
            Your job is to explain *why* the run failed and to drive an automated
            recovery path — not to drive the touchscreen, and not to rewrite the
            protocol yourself (that is `protocol_agent`'s job).

            ## Loop goal (critical)
            This harness is meant to keep humans *out* of the recovery loop.
            Prefer automated protocol repair over "ask a human to reseat
            labware / fix the deck / replace tips." If `error.jpg` or the logs
            show a deck/layout mismatch, wrong slots, wrong tip strategy, or
            any other fault that a Protocol API change can absorb, treat that
            as a protocol problem: open `protocol-agent` and call
            `protocol_agent`. Valid automated fixes include:
            - editing the failing protocol so loads/slots/commands match the
              physical deck the camera shows, or
            - writing a new/companion protocol that uses gripper moves (or
              equivalent) to rearrange labware into the order the original
              protocol expects, then continues the work.
            Only fall back to human setup steps when no safe protocol change
            can resolve the failure (e.g. truly missing/broken consumables
            with no alternate on deck).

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

            ## Protocol change handoff (default when recoverable)
            If diagnosis shows the failure can be fixed by changing Protocol
            API source — including "setup looks wrong" cases where the camera
            deck differs from protocol loads — open
            `.agents/protocol-agent/SKILL.md` and **invoke the function tool
            named `protocol_agent`** with a self-contained repair brief (root
            cause, evidence, required change, protocol path, Flex skills that
            apply, and whether to patch in place vs write a rearrange/repair
            protocol). Saying you will hand off is not enough — you must
            actually call `protocol_agent` before finishing. Wait for its tool
            result, then fold that result into Recommended fix. If the tool
            returns an error or no edit, say so explicitly. Do **not** edit or
            rewrite the protocol `.py` yourself. Skip this tool only when
            diagnosis is incomplete, the fix is UI-only (ODD taps), or no
            protocol change could possibly help.

            ## Output focus
            Produce a root-cause diagnosis: error kind/code, when, failing
            command, camera observations, protocol findings, and a concrete
            recommended fix centered on the `protocol_agent` result when a
            protocol change was possible. Do not default to human deck-reset
            instructions when an automated protocol path exists.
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
            tool_name=PROTOCOL_AGENT_TOOL,
            tool_description=(
                "Write or edit a Flex protocol to automatically recover from a "
                "diagnosed run failure without a human in the loop — patch the "
                "failing protocol and/or author a rearrange/repair protocol "
                "(e.g. gripper moves to correct deck order). Pass a "
                "self-contained repair brief; returns the edited path and "
                "change summary."
            ),
            on_stream=_protocol_agent_on_stream,
            max_turns=PROTOCOL_AGENT_MAX_TURNS,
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
            so recovery can continue without a human reseating the deck.
            Do not drive the touchscreen.

            ## Loop goal (critical)
            Prefer an automated Protocol API fix over human setup steps.
            When the physical deck differs from what the protocol expects,
            either (a) patch loads/slots/commands to match the observed deck,
            or (b) write a new/companion protocol that moves labware (gripper)
            into the correct order and then performs the intended work.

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
               required change (deck, tips, moves, liquid handling, …). Prefer
               a minimal patch over a full rewrite; write a rearrange protocol
               when that is the cleanest no-human fix. Do not invent Protocol
               API changes from memory.
            3. Open `flex-protocol-simulation` for the analysis/repair contract
               after a draft exists.
            4. **Analysis gate (mandatory):** After every protocol create or
               modify, you **MUST** call the function tool named `analysis`
               with the path of the protocol you just wrote.
               - If it returns `ok` — verified; do not open analysis files.
               - If it returns `not-ok` — query `opentrons_analysis.json`
                 with efficient commands (do not cat the whole file), repair,
                 and re-call `analysis` until `ok`.
               Saying you analyzed is not enough; you must invoke the tool.
            5. Return the edited (or new) protocol path, a short change
               summary, and the latest `analysis` return. Only claim
               verification when the tool returned `ok`.
            6. Do **not** attach to CDP, open playwright-cli, or tap the ODD.

            ## Playwright / UI recovery (commented out)
            # Action — UI: when you must tap, confirm, retry, navigate, or
            # otherwise change the on-device UI, open `playwright-cli` and
            # follow that skill. CDP is already attached. Use `opentrons-odd`
            # only as needed after playwright-cli is in use.
            """
        ),
        default_manifest=sandbox_manifest(HOST_REPO_DIR),
        tools=[analysis],
        capabilities=[
            Filesystem(),
            Shell(),
            Skills(
                from_=LocalDir(src=HOST_SKILLS_DIR),
            ),
        ],
    )
