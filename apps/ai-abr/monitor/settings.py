"""Clip timing and the fleet IPs the dashboard already shows."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from abr_runner.runner import ROBOTS, _repo

ACTIVE_STATUSES = {
    "running", "paused", "finishing", "blocked-by-open-door", "awaiting-recovery",
    "awaiting-recovery-paused", "awaiting-recovery-blocked-by-open-door", "stop-requested",
}
ERROR_STATUSES = {
    "awaiting-recovery", "awaiting-recovery-paused", "awaiting-recovery-blocked-by-open-door",
}
TERMINAL_STATUSES = {"succeeded", "failed", "stopped"}


def utcstamp() -> str:
    """Filesystem-safe UTC timestamp, such as 20260611T200145Z."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def stream_url(ip: str) -> str:
    """HLS camera playlist for a robot on port 31950."""
    return f"http://{ip}:31950/hls/stream.m3u8"


def dashboard_robots() -> list[tuple[str, str]]:
    """Name and IP for every robot on the fleet page."""
    return list(ROBOTS.items())


def video_dirs() -> tuple[Path, Path]:
    """Saved clips and the rolling buffer, both under this repo's abr_videos folder.

    Path joins with the platform separator, so the same folder works on Windows and Mac.
    """
    saved = (_repo() / "abr_videos").resolve()
    return saved, saved / "_recordings"


@dataclass
class ClipSettings:
    """How long to buffer, how long a clip is, and which events save one."""

    pre_error_seconds: int = 120
    post_error_seconds: int = 10
    segment_seconds: int = 10
    buffer_seconds: int = 180
    cooldown_seconds: int = 60
    max_clips: int = 5
    poll_interval_seconds: float = 3.0
    on_error_recovery: bool = True
    on_failed: bool = True
    on_command_error: bool = True


def clip_settings() -> ClipSettings:
    """Read clip timing from ABR_CLIP_* and ABR_MONITOR_POLL_S, else the defaults."""

    def num(name: str, default: float, cast: Callable[[str], float] = float) -> float:
        """Parse one environment variable, or return default when it is unset or blank."""
        raw = os.environ.get(name)
        return default if raw is None or raw == "" else cast(raw)

    return ClipSettings(
        pre_error_seconds=int(num("ABR_CLIP_PRE_S", 120)),
        post_error_seconds=int(num("ABR_CLIP_POST_S", 10)),
        segment_seconds=int(num("ABR_CLIP_SEGMENT_S", 10)),
        buffer_seconds=int(num("ABR_CLIP_BUFFER_S", 180)),
        cooldown_seconds=int(num("ABR_CLIP_COOLDOWN_S", 60)),
        max_clips=int(num("ABR_CLIP_MAX", 5)),
        poll_interval_seconds=num("ABR_MONITOR_POLL_S", 3.0),
    )
