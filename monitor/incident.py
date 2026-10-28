"""Write one error's clip and robot logs into a folder."""

from __future__ import annotations

import json
import logging
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from monitor.client import RobotClient
from monitor.recorder import Recorder
from monitor.settings import ClipSettings, utcstamp

log = logging.getLogger("monitor")


def fetch_logs(ip: str, dest: Path) -> str | None:
    """Download this robot's logs into dest and return the zip path."""
    from logs.robot_logs import get_logs

    return get_logs(dest, ip)


def prune_old_clips(output_dir: Path, keep: int) -> None:
    """Keep the newest incident folders and delete the rest."""
    if keep <= 0 or not output_dir.is_dir():
        return
    dirs = sorted(
        (path for path in output_dir.iterdir() if path.is_dir() and path.name != "_recordings"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for path in dirs[keep:]:
        shutil.rmtree(path, ignore_errors=True)


class Incident:
    """One saved error: the mp4, incident.json, and robot logs."""

    def __init__(
        self,
        robot_name: str,
        ip: str,
        settings: ClipSettings,
        output_dir: Path,
        recorder: Recorder,
        client: RobotClient,
        stop: threading.Event,
    ) -> None:
        """Remember where this robot's clip and logs should be written."""
        self.robot_name = robot_name
        self.ip = ip
        self.settings = settings
        self.output_dir = Path(output_dir)
        self.recorder = recorder
        self.client = client
        self.stop = stop

    def save(
        self, run: dict[str, Any], reason: str, detail: str | None, *,
        background: bool = True, video_error: str | None = None,
    ) -> Path:
        """Write the mp4 and incident.json, then collect the robot logs."""
        if self.settings.post_error_seconds > 0:
            self.stop.wait(self.settings.post_error_seconds)
        self.recorder.stop()
        run_id = str(run.get("id") or "unknown")
        incident_dir = self.output_dir / f"{self.robot_name}_{run_id[:8]}_{utcstamp()}"
        incident_dir.mkdir(parents=True, exist_ok=True)
        if video_error:
            log.error(
                "[%s] no clip: you don't have video enabled on your robot (%s)",
                self.robot_name, video_error,
            )
            clip_path = None
        else:
            clip_path = self.recorder.extract_clip(incident_dir, incident_dir.name, drop_active=False)
        self.recorder.cleanup()
        protocol = self._protocol(run)
        meta: dict[str, Any] = {
            "robot": self.robot_name, "robot_ip": self.ip, "run_id": run_id, "reason": reason,
            "status": run.get("status"), "protocol_name": protocol, "error_detail": detail,
            "errors": run.get("errors") or [], "detected_at": datetime.now(timezone.utc).isoformat(),
            "clip_path": clip_path,
        }
        if video_error:
            meta["video_error"] = video_error
        self._write_meta(incident_dir, meta)
        prune_old_clips(self.output_dir, self.settings.max_clips)
        if clip_path:
            log.info("[%s] saved %s", self.robot_name, clip_path)
        if background:
            threading.Thread(target=self._after, args=(incident_dir, meta), daemon=True).start()
        else:
            self._after(incident_dir, meta)
        return incident_dir

    def _protocol(self, run: dict[str, Any]) -> str:
        """Look up the protocol name, falling back to its id when the lookup fails."""
        try:
            return self.client.protocol_name(run.get("protocolId"))
        except Exception as exc:
            log.warning("[%s] protocol lookup failed: %s", self.robot_name, exc)
            return str(run.get("protocolId") or "Unknown protocol")

    def _after(self, incident_dir: Path, meta: dict[str, Any]) -> None:
        """Attach robot logs after the clip is already on disk."""
        try:
            log_zip = fetch_logs(self.ip, incident_dir)
        except Exception as exc:
            log.warning("[%s] log collection failed: %s", self.robot_name, exc)
            log_zip = None
        if log_zip:
            meta["log_zip"] = log_zip
        self._write_meta(incident_dir, meta)

    def _write_meta(self, incident_dir: Path, meta: dict[str, Any]) -> None:
        """Write incident.json, logging and continuing when the folder is already gone."""
        try:
            (incident_dir / "incident.json").write_text(json.dumps(meta, indent=2))
        except OSError as exc:
            log.warning("[%s] could not write incident.json: %s", self.robot_name, exc)
