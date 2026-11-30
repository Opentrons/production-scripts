"""Read the current run from a robot's HTTP API."""

from __future__ import annotations

import logging
from typing import Any

import requests

log = logging.getLogger("monitor")


def video_disabled_reason(settings: dict[str, Any] | None) -> str | None:
    """Why this robot will not produce a live clip, or None when the stream can run."""
    if not isinstance(settings, dict):
        return None
    camera = settings.get("cameraEnabled")
    live = settings.get("liveStreamEnabled")
    if camera is False and live is False:
        return "the camera and live video are both off"
    if camera is False:
        return "the camera is off"
    if live is False:
        return "live video is off"
    return None


class RobotClient:
    """The robot HTTP API on port 31950."""

    def __init__(self, ip: str, session: requests.Session | None = None) -> None:
        """Open an HTTP session aimed at this robot."""
        self.ip = ip
        self.session = session or requests.Session()
        self.session.headers["Opentrons-Version"] = "*"

    def get_current_run(self) -> dict[str, Any] | None:
        """The robot's current run, or None when no run is marked current."""
        response = self.session.get(f"http://{self.ip}:31950/runs", timeout=8)
        response.raise_for_status()
        runs = response.json().get("data") or []
        return next((run for run in runs if run.get("current")), None)

    def protocol_name(self, protocol_id: str | None) -> str:
        """The protocol's display name, or its id when the robot does not provide one."""
        if not protocol_id:
            return "Unknown protocol"
        try:
            response = self.session.get(f"http://{self.ip}:31950/protocols/{protocol_id}", timeout=5)
            response.raise_for_status()
            data = response.json().get("data") or {}
            meta = data.get("metadata") or {}
            name = meta.get("protocolName") or meta.get("protocol-name")
            files = data.get("files") or []
            if not name and files:
                name = files[0].get("name")
            return str(name or protocol_id)
        except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
            log.warning("protocol name for %s failed: %s", protocol_id, exc)
            return protocol_id

    def camera_settings(self) -> dict[str, Any] | None:
        """GET /camera enablement, or None when this robot has no camera API."""
        try:
            response = self.session.get(f"http://{self.ip}:31950/camera", timeout=5)
        except requests.RequestException as exc:
            log.warning("camera settings for %s failed: %s", self.ip, exc)
            return None
        if response.status_code == 404:
            return None
        response.raise_for_status()
        body = response.json()
        return body if isinstance(body, dict) else None
