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
            You are an error analysis agent.

            ## Skills entry layer (mandatory)
            Skills are mounted under `.agents/`. Before opening any other skill
            or searching the skills tree, open and follow
            `.agents/skill-context/SKILL.md` (skill name: `skill-context`).
            It is the first-layer router: use it to decide which later skills
            (if any) apply, then open only those. Do not open Flex, ODD, or
            Playwright skills until `skill-context` says they are needed.

            For on-robot failures, open `robot-log-triage` next and triage
            `logs/latest` (or the extracted log dir) with its summarizer —
            never cat whole api.log / serial.log files.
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
