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



def build_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    return SandboxAgent(
        name="Error agent",
        model=model,
        instructions=(
            """
            You are a root-cause diagnosis agent for Opentrons Flex run failures.
            Your job is to explain *why* the run failed and what should change —
            not to drive the touchscreen.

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
            evaluate the protocol itself (deck conventions, tip strategy, liquid
            handling, modules, etc. — whichever apply). Start with
            `opentrons-flex-protocol-authoring`, then only the nested skills
            under `.agents/opentrons-flex-skills/` that the protocol actually
            uses. Do not invent Protocol API rules from memory. Compare what
            the protocol intends with what the camera and logs show; call out
            agreements and contradictions.

            ## Output focus
            Produce a root-cause diagnosis: error kind/code, when, failing
            command, camera observations, protocol findings, and a concrete
            recommended fix (setup, recovery steps for a human, and/or protocol
            change). Do **not** attach to CDP, open playwright-cli, or tap the
            ODD in this mode.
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
