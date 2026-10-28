"""Start a watcher for every robot on the fleet page."""

from __future__ import annotations

import argparse
import logging
import shutil
import signal
import threading
from pathlib import Path
from types import FrameType

from abr_runner.runner import _load_env, _state
from monitor.settings import clip_settings, dashboard_robots
from monitor.watcher import RobotWatcher

log = logging.getLogger("monitor")


def serve(state: Path, stop: threading.Event, robots: list[tuple[str, str]] | None = None) -> None:
    """Watch the fleet until stop is set. Returns immediately when ffmpeg is missing."""
    if shutil.which("ffmpeg") is None:
        log.warning("ffmpeg is not on PATH; camera clips are off")
        return
    settings = clip_settings()
    output_dir, work_dir = Path(state) / "clips", Path(state) / "recordings"
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    fleet = dashboard_robots() if robots is None else robots
    watchers = [RobotWatcher(name, ip, settings, output_dir, work_dir, stop) for name, ip in fleet]
    for watcher in watchers:
        watcher.start()
    log.info("monitoring %d robot camera(s): %s", len(watchers), ", ".join(f"{name}@{ip}" for name, ip in fleet))
    try:
        while not stop.is_set():
            stop.wait(1.0)
    finally:
        stop.set()
        for watcher in watchers:
            watcher.join(timeout=10)


def main(argv: list[str] | None = None) -> None:
    """Run the watcher in the foreground until SIGINT or SIGTERM."""
    _load_env()
    parser = argparse.ArgumentParser(description="Record error clips from the fleet cameras")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg not found on PATH. Install it, then re-run.")
    stop = threading.Event()

    def _shutdown(signum: int, _frame: FrameType | None) -> None:
        """Ask every watcher to stop recording."""
        log.info("signal %s received, shutting down", signum)
        stop.set()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)
    serve(_state(), stop)


if __name__ == "__main__":
    main()
