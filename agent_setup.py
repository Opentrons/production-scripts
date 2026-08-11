import asyncio
from pathlib import Path

from agents import Runner
from agents.run import RunConfig
from agents.sandbox import Manifest, SandboxAgent, SandboxRunConfig
from agents.sandbox.capabilities import Filesystem, Shell, Skills
from agents.sandbox.entries import LocalDir
from agents.sandbox.sandboxes.unix_local import UnixLocalSandboxClient


EXAMPLE_DIR = Path(__file__).resolve().parent


def build_agent(model: str, HOST_REPO_DIR: Path, HOST_SKILLS_DIR: Path) -> SandboxAgent[None]:
    return SandboxAgent(
        name="Error agent",
        model=model,
        instructions=(
            """
            You are an error analysis and recovery agent.

            ## Skills entry layer (mandatory)
            Skills are mounted under `.agents/`. Before opening any other skill
            or searching the skills tree, open and follow
            `.agents/skill-context/SKILL.md` (skill name: `skill-context`).
            It is the first-layer router: use it to decide which later skills
            (if any) apply, then open only those.

            ## Diagnose then act
            1. Diagnosis: open `robot-log-triage` and triage `logs/latest`
               (or the extracted log dir) with its summarizer. Never cat whole
               api.log / serial.log. Error kinds vary every run — derive them
               from the current logs, do not assume a prior incident.
            2. Action: when you must tap, confirm, retry, navigate, or otherwise
               change the on-device UI, open `playwright-cli` and follow that
               skill. Do not perform UI actions from memory or from the log
               skill alone. Use `opentrons-odd` only as needed for ODD
               screen-map / conventions after playwright-cli is in use.
            """
        ),
        default_manifest=Manifest(
            root=str(HOST_REPO_DIR),
        ),
        capabilities=[
            Filesystem(),
            Shell(),
            Skills(
                from_=LocalDir(src=HOST_SKILLS_DIR),
            ),
        ],
    )
