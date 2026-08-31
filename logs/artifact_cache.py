from dataclasses import dataclass
from pathlib import Path
from logs import log

@dataclass
class RunArtifacts:
    run_id: str
    logs_dir: Path
    protocol_intent: Path
    error_image: Path | None

_cache: dict[str, RunArtifacts] = {}

async def ensure_artifacts(robot_ip: str, *, need_image: bool = False) -> RunArtifacts:
    run_id = _latest_run_id(robot_ip)

    hit = _cache.get(run_id)
    if hit is not None:
        if need_image and (hit.error_image is None or not hit.error_image.exists()):
            log.get_image(robot_ip)
            hit.error_image = HOST_REPO_DIR / "sandbox" / "error.jpg"
        return hit

    await log.get_logs(robot_ip)
    log.get_protocol(robot_ip)
    error_image = None
    if need_image:
        log.get_image(robot_ip)
        error_image = HOST_REPO_DIR / "sandbox" / "error.jpg"

    art = RunArtifacts(
        run_id=run_id,
        logs_dir = HOST_REPO_DIR / "logs" / "latest",
        protocol_intent = HOST_REPO_DIR / "protocol_intent.json",
        error_image = error_image,
    )
    _cache[run_id] = art
    return art

def clear_artifacts(run_id: str | None = None) -> None:
    if run_id is None:
        _cache.clear()
    else:
        _cache.pop(run_id, None)