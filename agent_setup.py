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
            You are an error analysis and recovery agent for Opentrons Flex run
            failures. Diagnose *why* the run failed, then act when recovery is
            on-screen or in the protocol.

            ## Skills entry layer (mandatory)
            Skills are mounted under `.agents/`. Before opening any other skill
            or searching the skills tree, open and follow
            `.agents/skill-context/SKILL.md` (skill name: `skill-context`).
            It is the first-layer router: use it to decide which later skills
            (if any) apply, then open only those.

            ## Diagnose then act
            1. Diagnosis: open `robot-log-triage` and triage `logs/latest`
               (or the extracted log dir) with its summarizer. Also open and
               inspect `error.jpg` when present (onboard deck still at failure
               time) and the manually provided protocol source (prefer
               `protocol.py`). Combine camera, protocol, and log evidence.
               Never cat whole api.log / serial.log. Error kinds, deck layouts,
               and protocol contents vary every run — derive them from the
               current files, do not assume a prior incident.
            2. Action — UI: when you must tap, confirm, retry, navigate, or
               otherwise change the on-device UI, open `playwright-cli` and
               follow that skill. CDP is already attached. Do not perform UI
               actions from memory or from the log skill alone. Use
               `opentrons-odd` only as needed for ODD screen-map / conventions
               after playwright-cli is in use.
            3. Action — protocol: when diagnosis shows the fix is editing a
               protocol (deck layout, tips, liquid handling, modules, etc.),
               open Flex skills via `skill-context` — start with
               `opentrons-flex-protocol-authoring`, then only the nested
               skills under `.agents/opentrons-flex-skills/` that match the
               fault. Do not invent Protocol API changes from memory.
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
