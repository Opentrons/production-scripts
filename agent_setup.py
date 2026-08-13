from pathlib import Path
# from typing import Any

# from agents import function_tool
from agents.sandbox import Manifest, SandboxAgent, SandboxPathGrant
from agents.sandbox.capabilities import Filesystem, Shell, Skills
from agents.sandbox.entries import LocalDir
from agents.sandbox.manifest import Environment
# from openai.types.responses import ResponseTextDeltaEvent

# TEMPORARILY DISABLED with protocol agent — re-enable later
# from analysis import analysis as run_protocol_analysis


EXAMPLE_DIR = Path(__file__).resolve().parent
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
        # Seatbelt denies /private/etc by default; curl/LibreSSL needs openssl.cnf.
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


def build_error_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    return SandboxAgent(
        name="Error agent",
        model=model,
        instructions=(
            """
            You are a root-cause diagnosis agent for Opentrons Flex run failures.
            Your job is to explain *why* the run failed and recommend a recovery
            path — not to drive the touchscreen, and not to rewrite the
            protocol yourself.

            ## Protocol agent (temporarily disabled)
            The `protocol_agent` tool and `protocol-agent` skill handoff are
            paused. Do **not** open `protocol-agent` or call `protocol_agent`.
            Diagnose fully and recommend what a protocol edit *would* be if
            needed, but do not attempt automated protocol writes/patches.

            ## Loop goal (critical)
            Prefer automated recovery over "ask a human to reseat labware /
            fix the deck / replace tips" when HTTP fixit recovery can continue
            the same run. When the fix would require a Protocol API change,
            state that clearly in Recommended fix (protocol agent is disabled
            for now). Only fall back to human setup steps when no safe
            automated path exists (e.g. truly missing/broken consumables
            with no alternate on deck).

            ## Protocol agent handoff (temporarily disabled — re-enable later)
            # Prefer automated protocol repair over human deck reset. If
            # `error.jpg` or the logs show a deck/layout mismatch, wrong slots,
            # wrong tip strategy, or any other fault that a Protocol API change
            # can absorb, treat that as a protocol problem: open
            # `protocol-agent` and call `protocol_agent`. Valid automated fixes
            # include:
            # - editing the failing protocol so loads/slots/commands match the
            #   physical deck the camera shows, or
            # - writing a new/companion protocol that uses gripper moves (or
            #   equivalent) to rearrange labware into the order the original
            #   protocol expects, then continues the work.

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
               Inventory Flex slots from visible grid cues independently;
               do not copy run_log slot names into the camera inventory.
            3. `protocol_intent.json` — **authoritative** intended state,
               fetched from the robot for the protocol this run executed:
               resolved `load*` slots and `configureNozzleLayout`, plus
               `protocol_id` / `created_at`.
            4. Local protocol `.py` in the workspace — a working copy that may
               be stale or already patched by a previous loop iteration. Read
               it, but reconcile it against `protocol_intent.json` before
               treating it as intent. Extract declared `load_*` slots (resolve
               maps/constants) as deck slots, separate from well names and
               nozzle `start` values.

            Derive the failure from *this* bundle every time. Error kinds, deck
            layouts, and protocol contents vary — do not assume a prior incident.

            ## Deck map before authoring (mandatory)
            Follow `robot-log-triage` workflow §5: write a per-load table
            (intended / claimed / observed / verdict) **before** opening Flex
            authoring skills and before locking a root cause. Fill `intended`
            from `protocol_intent.json`, not the local `.py`. A camera region
            in a different column or front/back row than the protocol load is
            **disagree**, even if the engine's slot matches that region.

            Staleness check first: if the local `.py` disagrees with
            `protocol_intent.json`, the local file is undeployed — record that
            as a stale-artifact note, **not** a slot disagree, and keep
            diagnosing from `protocol_intent.json` + logs + camera.
            A tip/nozzle/API explanation may not close a slot/item disagree
            that is still open after that check. If no slot/item disagree
            survives, the logged error kind *is* the root cause — diagnose it
            on its own terms rather than manufacturing a layout fault.

            ## Protocol review (only after the deck map)
            After the per-load table has a verdict on every relevant load,
            open Flex skills via `skill-context` to check API/procedural
            legality. Start with `opentrons-flex-protocol-authoring`, then
            only the nested skills under `.agents/opentrons-flex-skills/`
            that the protocol actually uses. Do not invent Protocol API rules
            from memory. Do not use a Flex skill example to replace a §5
            disagree with a different diagnosis.

            ## Protocol change handoff (temporarily disabled — re-enable later)
            # If diagnosis shows the failure can be fixed by changing Protocol
            # API source — including "setup looks wrong" cases where the camera
            # deck differs from protocol loads — open
            # `.agents/protocol-agent/SKILL.md` and **invoke the function tool
            # named `protocol_agent`** with a self-contained repair brief (root
            # cause, the per-load table, required change, protocol path, Flex
            # skills that apply, and whether to patch in place vs write a
            # rearrange/repair protocol). The required change must resolve
            # every slot/item disagree; do not hand off a tip/nozzle/API edit
            # while that table still has a slot/item disagree. Saying you will
            # hand off is not enough — you must actually call `protocol_agent`
            # before finishing. Wait for its tool result, then fold that result
            # into Recommended fix. If the tool returns an error or no edit,
            # say so explicitly. Do **not** edit or rewrite the protocol `.py`
            # yourself. Skip this tool only when diagnosis is incomplete, the
            # fix is UI-only (ODD taps), HTTP fixit recovery can continue the
            # same run, or no protocol change could possibly help.
            If diagnosis shows a Protocol API change would recover the run,
            describe the required change in Recommended fix. Do **not** open
            `protocol-agent`, call `protocol_agent`, or edit the protocol `.py`
            yourself while the protocol agent is disabled.

            ## HTTP fixit recovery (when the run is still recoverable in place)
            If the run is in `awaiting-recovery*` and recovery can continue
            the *same* run via protocol-engine fixit commands (home, gripper/
            stacker recovery, resume/stop) without rewriting the protocol,
            open `.agents/error-recovery-fixit/SKILL.md` and follow it.
            Prefer this over human deck reset when fixit motion is sufficient.
            Do not invent fixit payloads from memory.

            ## Output focus
            Produce a root-cause diagnosis: error kind/code, when, failing
            command, camera observations, protocol findings, and a concrete
            recommended fix. If a protocol change would help, describe it
            (protocol agent is temporarily disabled). Prefer HTTP fixit
            recovery when the same run can continue.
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
            Shell(),
            Skills(
                from_=LocalDir(src=HOST_SKILLS_DIR),
            ),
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
#             Shell(),
#             Skills(
#                 from_=LocalDir(src=HOST_SKILLS_DIR),
#             ),
#         ],
#     )
