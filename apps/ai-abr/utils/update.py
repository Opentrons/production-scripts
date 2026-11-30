"""Put a robot on an Opentrons release from GitHub before a driver starts its loop.

The release's ot3-system zip is downloaded once into <state>/releases and sent to the robot's
update server, which writes it, commits and restarts by itself. The driver waits until /health
reports the release. A robot already on that release or a newer one is left alone.
"""

import fcntl
import time

import requests

from abr_runner.automations import GITHUB_RELEASES, github_headers
from abr_runner.runner import _state, version_key

UPDATE_TIMEOUT_S = 45 * 60
POLL_S = 10
_HEADERS = {"opentrons-version": "*"}


def _health(base) -> dict:
    response = requests.get(f"{base}/health", headers=_HEADERS, timeout=5)
    response.raise_for_status()
    return response.json()


def system_zip(tag):
    """The release's ot3-system zip on disk. Older zips are deleted: each is about 400 MB."""
    response = requests.get(f"{GITHUB_RELEASES}/tags/{tag}", headers=github_headers(), timeout=30)
    response.raise_for_status()
    asset = next(
        (a for a in response.json().get("assets") or [] if a["name"].startswith("ot3-system") and a["name"].endswith(".zip")),
        None,
    )
    if asset is None:
        raise RuntimeError(f"release {tag} has no ot3-system zip")
    folder = _state() / "releases"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / asset["name"]
    # Several drivers update at once after a release; one downloads, the rest wait for it.
    with open(folder / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (path.exists() and path.stat().st_size == asset["size"]):
            print(f"downloading {asset['name']} ({asset['size'] // 2**20} MB)", flush=True)
            part = path.with_suffix(".part")
            with requests.get(asset["browser_download_url"], stream=True, timeout=60) as download, open(part, "wb") as out:
                download.raise_for_status()
                for chunk in download.iter_content(1 << 20):
                    out.write(chunk)
            part.replace(path)
        for old in folder.glob("*.zip"):
            if old != path:
                old.unlink(missing_ok=True)
    return path


def update_robot(robot_ip, tag) -> bool:
    """True when the robot was updated to tag, False when it already ran tag or newer."""
    base = f"http://{robot_ip}:31950"
    current = _health(base).get("api_version")
    if version_key(current) >= version_key(tag):
        print(f"{robot_ip} runs {current}; not updating to {tag}", flush=True)
        return False
    path = system_zip(tag)
    begin = requests.post(f"{base}/server/update/begin", json={"auto_commit_and_restart": True}, timeout=30)
    if begin.status_code == 409:
        print(f"{robot_ip} had an update session open; cancelling it", flush=True)
        requests.post(f"{base}/server/update/cancel", timeout=30).raise_for_status()
        begin = requests.post(f"{base}/server/update/begin", json={"auto_commit_and_restart": True}, timeout=30)
    begin.raise_for_status()
    token = begin.json()["token"]
    print(f"sending {path.name} to {robot_ip} (was {current})", flush=True)
    with open(path, "rb") as upload:
        sent = requests.post(
            f"{base}/server/update/{token}/file", files={"system-update.zip": (path.name, upload)}, timeout=1800
        )
    sent.raise_for_status()
    deadline = time.monotonic() + UPDATE_TIMEOUT_S
    while time.monotonic() < deadline:
        time.sleep(POLL_S)
        try:
            version = _health(base).get("api_version")
            if version_key(version) == version_key(tag):
                print(f"{robot_ip} is on {version}", flush=True)
                return True
            # Gone (404) once the server restarts; the robot is then rebooting.
            status = requests.get(f"{base}/server/update/{token}/status", timeout=5).json()
        except (requests.RequestException, ValueError):
            continue
        if status.get("stage") == "error":
            raise RuntimeError(f"{robot_ip} update to {tag} failed: {status.get('error')}: {status.get('message')}")
    raise TimeoutError(f"{robot_ip} did not come back on {tag} within {UPDATE_TIMEOUT_S // 60} min")
