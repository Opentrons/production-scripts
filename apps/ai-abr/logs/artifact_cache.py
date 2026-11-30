from dataclasses import dataclass
from pathlib import Path
from logs import log
import requests

HOST_REPO_DIR = Path(__file__).parent.parent / "sandbox"
MARKER = ".run_id"  # inside logs/latest: which run's logs are on disk

@dataclass
class RunArtifacts:
    run_id: str
    logs_dir: Path
    protocol_intent: Path
    error_image: Path | None

_cache: dict[str, RunArtifacts] = {}

def _latest_run_id(robot_ip: str) -> str:
    headers = {"opentrons-version": "*"}
    base = f"http://{robot_ip}:31950"
    data = requests.get(
        f"{base}/runs",
        headers=headers,
        params={"pageLength": 1},
        timeout=10,
    ).json()["data"]
    if not data:
        raise RuntimeError("No runs found")
    return data[0]["id"]

def _on_disk(logs_dir: Path, run_id: str) -> bool:
    # Another process (or a published summary/jira collection) may have replaced logs/latest.
    try:
        return (logs_dir / MARKER).read_text() == run_id
    except OSError:
        return False

async def ensure_artifacts(robot_ip: str, *, need_image: bool = False) -> RunArtifacts:
    run_id = _latest_run_id(robot_ip)

    hit = _cache.get(run_id)
    if hit is not None and _on_disk(hit.logs_dir, run_id):
        if need_image and (hit.error_image is None or not hit.error_image.exists()):
            log.get_image(robot_ip)
            hit.error_image = HOST_REPO_DIR / "error.jpg"
        return hit

    await log.get_logs(robot_ip)
    (HOST_REPO_DIR / "logs" / "latest" / MARKER).write_text(run_id)
    log.get_protocol(robot_ip)  
    error_image = None
    if need_image:
        log.get_image(robot_ip)
        error_image = HOST_REPO_DIR / "error.jpg"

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
