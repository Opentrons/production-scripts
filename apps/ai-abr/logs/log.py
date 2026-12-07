import shutil
import zipfile
import json
import requests
from pathlib import Path

from abr_runner.runner import _repo
from logs.robot_logs import get_logs as get_robot_logs

_DEFAULT_SANDBOX_DIR = Path(__file__).resolve().parent.parent / "sandbox"
HOST_REPO_DIR = _DEFAULT_SANDBOX_DIR


def _sandbox_dir() -> Path:
    return HOST_REPO_DIR if HOST_REPO_DIR != _DEFAULT_SANDBOX_DIR else _repo() / "sandbox"


def _fetch_logs(robot_ip: str, latest: Path) -> None:
    if latest.exists():
        shutil.rmtree(latest)
    latest.mkdir(parents=True)

    zip_path = Path(get_robot_logs(latest, robot_ip))
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(latest)


async def get_logs(robot_ip: str):
    """
    Get the logs from the robot.
    """
    _fetch_logs(robot_ip, _sandbox_dir() / "logs" / "latest")


def collect(robot_ip: str, root: Path, need_image: bool = False) -> None:
    """Blocking. Fetch logs, protocol intent, and optionally the error image into root.

    Run it in a thread: it does several seconds of network and SSH work.
    """
    _fetch_logs(robot_ip, root / "logs" / "latest")
    get_protocol(robot_ip, root)
    if need_image:
        get_image(robot_ip, root)


def get_image(robot_ip: str, root: Path | None = None):
    """
    Get the image from the robot.
    """
    root = root or _sandbox_dir()
    root.mkdir(parents=True, exist_ok=True)
    headers = {"opentrons-version": "*"}
    base = f"http://{robot_ip}:31950"
    run_id = requests.get(
        f"{base}/runs", headers=headers, params={"pageLength": 1}, timeout=10
    ).json()["data"][0]["id"]
    images = requests.get(
        f"{base}/dataFiles/{run_id}/images", headers=headers, timeout=10
    ).json()["data"]
    dest = root / "error.jpg"
    if not images:
        dest.unlink(missing_ok=True)
        return None
    image = requests.get(
        f"{base}/dataFiles/{images[0]['id']}/download", headers=headers, timeout=30
    )
    image.raise_for_status()
    dest.write_bytes(image.content)
    return image.content

def get_protocol(robot_ip: str, root: Path | None = None):
    """
    Get the protocol from the robot.
    """
    root = root or _sandbox_dir()
    root.mkdir(parents=True, exist_ok=True)
    headers = {"opentrons-version": "*"}
    base = f"http://{robot_ip}:31950"
    run = requests.get(
        f"{base}/runs", headers=headers, params={"pageLength": 1}, timeout=10
    ).json()["data"][0]
    protocol = requests.get(
        f"{base}/protocols/{run['protocolId']}", headers=headers, timeout=10
    ).json()["data"]
    analysis_id = protocol["analysisSummaries"][-1]["id"]
    analysis = requests.get(
        f"{base}/protocols/{protocol['id']}/analyses/{analysis_id}/asDocument",
        headers=headers,
        timeout=30,
    ).json()
    (root / "protocol_intent.json").write_text(
        json.dumps(
            {
                "protocol_id": protocol["id"],
                "created_at": protocol["createdAt"],
                "files": protocol["files"],
                "commands": [
                    {"commandType": c["commandType"], "params": c["params"]}
                    for c in analysis["commands"]
                    if c["commandType"].startswith("load")
                    or c["commandType"] == "configureNozzleLayout"
                ],
            },
            indent=2,
        )
    )
