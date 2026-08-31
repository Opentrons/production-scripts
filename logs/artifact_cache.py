from dataclasses import dataclass
from pathlib import Path

@dataclass
class RunArtifacts:
    run_id: str
    logs_dir: Path
    protocol_intent: Path
    error_image: Path | None

_cache: dict[str, RunArtifacts] = {}

async def ensure_artifacts()