"""Poll one robot and record while its run is active."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

import requests

from monitor.client import RobotClient, video_disabled_reason
from monitor.incident import Incident
from monitor.recorder import Recorder, RecorderSupervisor
from monitor.settings import ACTIVE_STATUSES, ERROR_STATUSES, TERMINAL_STATUSES, ClipSettings
from monitor.triggers import RunState, next_trigger, seed_state

log = logging.getLogger("monitor")


class RobotWatcher(threading.Thread):
    """Poll one robot, record while it runs, and save a clip when it errors."""

    def __init__(
        self, name: str, ip: str, settings: ClipSettings, output_dir: Path, work_dir: Path,
        stop: threading.Event, client: RobotClient | None = None, recorder: Recorder | None = None,
    ) -> None:
        """Wire one robot's HTTP client, ffmpeg buffer, and incident writer."""
        super().__init__(name=f"watch-{name}", daemon=True)
        self.robot_name = name
        self.ip = ip
        self.settings = settings
        self.output_dir = Path(output_dir)
        self.stop = stop
        self.client = client or RobotClient(ip)
        self.recorder = recorder or Recorder(name, ip, work_dir, settings)
        self.supervisor = RecorderSupervisor(name, self.recorder)
        self.clips = Incident(name, ip, settings, self.output_dir, self.recorder, self.client, stop)
        self.state: RunState | None = None
        self.seen = False
        self.paused = False
        self.reachable = True
        self.video_reason: str | None = None
        self._video_checked = False

    def run(self) -> None:
        """Poll until stop is set, backing off when the robot cannot be reached."""
        backoff = self.settings.poll_interval_seconds
        while not self.stop.is_set():
            try:
                current = self.client.get_current_run()
                if not self.reachable:
                    log.info("[%s] reachable again", self.robot_name)
                    self.reachable = True
                self.handle(current, time.monotonic())
                backoff = self.settings.poll_interval_seconds
            except requests.RequestException as exc:
                if self.reachable:
                    log.warning("[%s] unreachable: %s", self.robot_name, exc)
                    self.reachable = False
                backoff = min(backoff * 1.5, 30.0)
            except Exception:
                log.exception("[%s] unexpected error", self.robot_name)
                backoff = min(backoff * 1.5, 30.0)
            if (
                self.state is not None
                and not self.state.finished
                and not self.paused
                and not self._video_block()
            ):
                try:
                    self.supervisor.ensure(time.monotonic())
                except Exception:
                    log.exception("[%s] recorder restart failed", self.robot_name)
            self.stop.wait(backoff)
        self._stop_recording()

    def _stop_recording(self) -> None:
        """Stop ffmpeg and delete this robot's segment buffer."""
        self.recorder.stop()
        self.recorder.cleanup()

    def handle(self, run: dict[str, Any] | None, now: float) -> None:
        """Update recording and triggers from one poll of the current run."""
        if run is None or (run.get("status") or "") == "idle":
            if self.state is not None:
                self._stop_recording()
            self.state = None
            self.paused = False
            self.seen = True
            return
        run_id = str(run.get("id") or "")
        status = str(run.get("status") or "")
        if self.state is None or self.state.run_id != run_id:
            self._stop_recording()
            self.supervisor.reset()
            self.paused = False
            self.state = seed_state(run, startup=not self.seen)
            self.video_reason = None
            self._video_checked = False
            log.info("[%s] monitoring run %s (status=%s)", self.robot_name, run_id[:8], status)
        if self.state.finished:
            self.seen = True
            return
        if status in TERMINAL_STATUSES:
            self._maybe(run, now)
            if status == "succeeded":
                log.info("[%s] run %s finished", self.robot_name, run_id[:8])
            self._stop_recording()
            self.state.finished = True
            self.paused = False
            self.seen = True
            return
        if status in ACTIVE_STATUSES:
            self._track_active(status, now)
        self._maybe(run, now)
        self.seen = True

    def _track_active(self, status: str, now: float) -> None:
        """Record while the run is moving, and pause the buffer during error recovery."""
        assert self.state is not None
        if status in ERROR_STATUSES:
            self.paused = True
            if self.state.recovery_reported:
                self.recorder.stop()
            self.state.in_recovery = True
            return
        if self.state.in_recovery:
            self.state.failed_reported = False
        self.paused = False
        if self._video_block():
            return
        self.supervisor.ensure(now)
        self.recorder.prune()
        if self.state.recovery_reported:
            self.state.recovery_reported = False
        self.state.in_recovery = False

    def _maybe(self, run: dict[str, Any], now: float) -> None:
        """Save a clip when this poll has a new error, then remember that it was reported."""
        if self.state is None:
            return
        found = next_trigger(run, self.state, self.settings, now)
        if found is None:
            return
        reason, detail = found
        self.state.reported_error_ids.update(
            error.get("id") for error in run.get("errors") or [] if isinstance(error, dict) and error.get("id")
        )
        if (run.get("status") or "") in ERROR_STATUSES:
            self.state.recovery_reported = True
        self.state.failed_reported = True
        self.state.last_clip_ts = now
        suffix = f": {detail}" if detail else ""
        log.warning("[%s] %s on run %s%s", self.robot_name, reason, str(run.get("id") or "")[:8], suffix)
        self.on_incident(run, reason, detail)

    def on_incident(self, run: dict[str, Any], reason: str, detail: str | None) -> None:
        """Save the clip for an error. Tests replace this to record the event without ffmpeg."""
        self.clips.save(run, reason, detail, video_error=self.video_reason)

    def save_clip(self, run: dict[str, Any], reason: str, detail: str | None, *, background: bool = True) -> Path:
        """Write this run's clip and logs into a new incident folder."""
        return self.clips.save(run, reason, detail, background=background, video_error=self.video_reason)

    def _video_block(self) -> str | None:
        """The reason live video is off for this run. None means the camera stream can be recorded."""
        if self._video_checked:
            return self.video_reason
        self._video_checked = True
        getter = getattr(self.client, "camera_settings", None)
        if getter is None:
            return None
        try:
            reason = video_disabled_reason(getter())
        except requests.RequestException as exc:
            log.warning("[%s] could not read camera settings: %s", self.robot_name, exc)
            return None
        if reason:
            self.video_reason = reason
            log.error(
                "[%s] you don't have video enabled on your robot (%s)",
                self.robot_name, reason,
            )
        return reason
