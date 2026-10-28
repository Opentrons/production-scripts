"""Rolling ffmpeg buffer of a robot's HLS camera."""

from __future__ import annotations

import logging
import math
import os
import shutil
import subprocess
import time
from pathlib import Path

from monitor.settings import ClipSettings, stream_url

log = logging.getLogger("monitor")

# A dead HLS stream makes ffmpeg exit immediately. After this many quick exits,
# wait before starting it again so a down camera cannot spawn a process per poll.
STREAM_DOWN_AFTER_FAILURES = 3
STREAM_RETRY_BACKOFF = 60.0


def choose_segments(
    segments: list[tuple[str, float]], now: float, settings: ClipSettings, drop_active: bool
) -> list[str]:
    """Segment paths covering the pre-error window, oldest first. The file still being written is dropped."""
    if drop_active and len(segments) > 1 and (now - segments[-1][1]) < settings.segment_seconds:
        segments = segments[:-1]
    window = settings.pre_error_seconds + settings.post_error_seconds
    wanted = math.ceil(window / settings.segment_seconds) + 1
    return [path for path, _mtime in segments[-wanted:]]


class Recorder:
    """ffmpeg writing the HLS camera into a rolling buffer of .ts segments."""

    def __init__(self, name: str, ip: str, work_dir: Path, settings: ClipSettings) -> None:
        """Point the buffer at this robot's camera and a per-robot segment directory."""
        self.name = name
        self.ip = ip
        self.settings = settings
        self.seg_dir = Path(work_dir) / name
        self._proc: subprocess.Popen[bytes] | None = None

    @property
    def running(self) -> bool:
        """Whether the ffmpeg process is still alive."""
        return self._proc is not None and self._proc.poll() is None

    def start(self) -> None:
        """Start ffmpeg when it is not already recording this camera."""
        if self.running:
            return
        self.seg_dir.mkdir(parents=True, exist_ok=True)
        pattern = str(self.seg_dir / "seg_%07d.ts")
        self._proc = subprocess.Popen(
            ["ffmpeg", "-nostdin", "-loglevel", "warning", "-fflags", "+genpts", "-i", stream_url(self.ip),
             "-c", "copy", "-f", "segment", "-segment_time", str(self.settings.segment_seconds),
             "-segment_format", "mpegts", "-strftime", "0", pattern],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    def stop(self) -> None:
        """Terminate ffmpeg, killing it if it does not exit within five seconds."""
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    def prune(self) -> None:
        """Delete segments older than the configured buffer window."""
        cutoff = time.time() - self.settings.buffer_seconds
        if not self.seg_dir.is_dir():
            return
        for path in self.seg_dir.glob("*.ts"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except FileNotFoundError:
                pass

    def cleanup(self) -> None:
        """Delete every segment recorded for this robot."""
        shutil.rmtree(self.seg_dir, ignore_errors=True)

    def _segments(self) -> list[tuple[str, float]]:
        """Segment paths and mtimes, oldest first."""
        if not self.seg_dir.is_dir():
            return []
        found: list[tuple[str, float]] = []
        for path in self.seg_dir.glob("*.ts"):
            try:
                found.append((str(path), path.stat().st_mtime))
            except FileNotFoundError:
                continue
        return sorted(found, key=lambda item: item[1])

    def extract_clip(self, dest: Path, base_name: str, *, drop_active: bool) -> str | None:
        """Join the newest segments into one mp4 and return its path."""
        chosen = choose_segments(self._segments(), time.time(), self.settings, drop_active)
        if not chosen:
            log.warning("[%s] no recorded segments to clip", self.name)
            return None
        dest.mkdir(parents=True, exist_ok=True)
        clip_path = dest / f"{base_name}.mp4"
        concat = "concat:" + "|".join(os.path.abspath(path) for path in chosen)
        try:
            subprocess.run(
                ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-fflags", "+genpts", "-i", concat,
                 "-c", "copy", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", str(clip_path)],
                check=True, timeout=120,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            log.error("[%s] clip extraction failed: %s", self.name, exc)
            return None
        return str(clip_path)


class RecorderSupervisor:
    """Restart ffmpeg, and back off when the camera stream is down."""

    def __init__(self, name: str, recorder: Recorder) -> None:
        """Track stream health for one robot's recorder."""
        self.name = name
        self.recorder = recorder
        self.reset()

    def reset(self) -> None:
        """Forget stream failures so the next run records immediately."""
        self.fails = 0
        self.stream_ok = True
        self._counted = True
        self._started = 0.0
        self._retry_at = 0.0

    def ensure(self, now: float) -> None:
        """Keep ffmpeg running, waiting STREAM_RETRY_BACKOFF after repeated instant exits."""
        if self.recorder.running:
            if now - self._started > 3.0:
                self.fails = 0
                self._counted = True
                self.stream_ok = True
            return
        if not self._counted:
            self.fails += 1
            self._counted = True
            if self.fails == STREAM_DOWN_AFTER_FAILURES and self.stream_ok:
                log.warning("[%s] video stream unavailable; retrying every %.0fs", self.name, STREAM_RETRY_BACKOFF)
                self.stream_ok = False
        if now < self._retry_at:
            return
        self.recorder.start()
        self._started = now
        self._counted = False
        backoff = self.fails >= STREAM_DOWN_AFTER_FAILURES
        self._retry_at = now + (STREAM_RETRY_BACKOFF if backoff else 0.0)
