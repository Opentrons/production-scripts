import shutil
import zipfile
import json
import requests
from pathlib import Path

from logs.robot_logs import get_logs as get_robot_logs

HOST_REPO_DIR = Path(__file__).parent.parent / "sandbox"

async def get_logs(robot_ip: str):
    """
    Get the logs from the robot.
    """
    latest = HOST_REPO_DIR / "logs" / "latest"
    if latest.exists():
        shutil.rmtree(latest)
    latest.mkdir(parents=True)

    zip_path = Path(get_robot_logs(latest, robot_ip))
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(latest)

def get_image(robot_ip: str):
    """
    Get the image from the robot.
    """
    headers = {"opentrons-version": "*"}
    base = f"http://{robot_ip}:31950"
    run_id = requests.get(
        f"{base}/runs", headers=headers, params={"pageLength": 1}, timeout=10
    ).json()["data"][0]["id"]
    images = requests.get(
        f"{base}/dataFiles/{run_id}/images", headers=headers, timeout=10
    ).json()["data"]
    dest = HOST_REPO_DIR / "error.jpg"
    if not images:
        dest.unlink(missing_ok=True)
        return None
    image = requests.get(
        f"{base}/dataFiles/{images[0]['id']}/download", headers=headers, timeout=30
    )
    image.raise_for_status()
    dest.write_bytes(image.content)
    return image.content

def get_protocol(robot_ip: str):
    """
    Get the protocol from the robot.
    """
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
    (HOST_REPO_DIR / "protocol_intent.json").write_text(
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
