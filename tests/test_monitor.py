"""python tests/test_monitor.py"""

import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from abr_runner.runner import ROBOTS
from monitor.client import RobotClient, video_disabled_reason
from monitor.incident import prune_old_clips
from monitor.recorder import STREAM_RETRY_BACKOFF, RecorderSupervisor, choose_segments
from monitor.settings import ClipSettings, clip_settings, dashboard_robots, stream_url, video_dirs
from monitor.triggers import next_trigger, seed_state
from monitor.watcher import RobotWatcher
import monitor.incident as incident
import monitor.service as service


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


class _Session:
    def __init__(self):
        self.headers = {}
        self.urls = []

    def get(self, url, timeout=None):
        self.urls.append(url)
        if url.endswith("/runs"):
            return _Resp(
                {
                    "data": [
                        {"id": "old", "current": False},
                        {"id": "run-current", "current": True, "status": "running"},
                    ]
                }
            )
        return _Resp({"data": {"metadata": {"protocolName": "Soak"}}})


class _Recorder:
    def __init__(self):
        self.running = False
        self.events = []

    def start(self):
        self.running = True
        self.events.append("start")

    def stop(self):
        self.running = False
        self.events.append("stop")

    def prune(self):
        self.events.append("prune")

    def cleanup(self):
        self.events.append("cleanup")

    def extract_clip(self, dest, base, drop_active=False):
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        clip = dest / f"{base}.mp4"
        clip.write_bytes(b"clip")
        return str(clip)


class _Dying:
    def __init__(self):
        self.running = False
        self.starts = 0

    def start(self):
        self.starts += 1
        self.running = False


def _settings(**overrides):
    settings = ClipSettings(post_error_seconds=0, cooldown_seconds=60)
    for key, value in overrides.items():
        setattr(settings, key, value)
    return settings


def _watcher(tmp, recorder=None):
    watcher = RobotWatcher(
        "abr1",
        "10.0.0.8",
        _settings(),
        Path(tmp),
        Path(tmp) / "work",
        threading.Event(),
        client=SimpleNamespace(protocol_name=lambda _protocol_id: "Soak"),
        recorder=recorder or _Recorder(),
    )
    watcher.incidents = []
    watcher.on_incident = lambda run, reason, detail: watcher.incidents.append(
        (reason, detail, run.get("id"))
    )
    return watcher


def _run(status, errors=None, run_id="abcdef1234567890"):
    return {"id": run_id, "status": status, "errors": errors or [], "protocolId": "p1"}


def test_video_disabled():
    assert video_disabled_reason(None) is None
    assert video_disabled_reason({"cameraEnabled": True, "liveStreamEnabled": True}) is None
    assert video_disabled_reason({"cameraEnabled": False, "liveStreamEnabled": True}) == "the camera is off"
    assert video_disabled_reason({"cameraEnabled": True, "liveStreamEnabled": False}) == "live video is off"
    assert video_disabled_reason({"cameraEnabled": False, "liveStreamEnabled": False}) == (
        "the camera and live video are both off"
    )
    with tempfile.TemporaryDirectory() as raw:
        recorder = _Recorder()

        class _CameraOff:
            def camera_settings(self):
                return {"cameraEnabled": True, "liveStreamEnabled": False}

            def protocol_name(self, _protocol_id):
                return "Soak"

        watcher = RobotWatcher(
            "abr1", "10.0.0.8", _settings(), Path(raw), Path(raw) / "work", threading.Event(),
            client=_CameraOff(), recorder=recorder,
        )
        watcher.handle(None, 0)
        watcher.handle(_run("running"), 10)
        assert watcher.video_reason == "live video is off"
        assert "start" not in recorder.events


def test_fleet_and_stream():
    assert dashboard_robots() == list(ROBOTS.items())
    assert stream_url("10.14.19.116") == "http://10.14.19.116:31950/hls/stream.m3u8"
    session = _Session()
    client = RobotClient("10.0.0.5", session=session)
    assert client.session.headers["Opentrons-Version"] == "*"
    assert client.get_current_run()["id"] == "run-current"
    assert client.protocol_name("p1") == "Soak"


def test_triggers_and_startup():
    settings = _settings()
    state = seed_state(_run("awaiting-recovery", [{"id": "e1", "detail": "old"}]), startup=True)
    assert next_trigger(_run("awaiting-recovery", [{"id": "e1"}]), state, settings, 10) is None
    fresh = seed_state(_run("running"), startup=False)
    assert next_trigger(_run("running", [{"id": "e1", "detail": "tip"}]), fresh, settings, 10) == (
        "command_error",
        "tip",
    )
    fresh.reported_error_ids.add("e1")
    fresh.last_clip_ts = 10
    assert next_trigger(_run("running", [{"id": "e2", "detail": "again"}]), fresh, settings, 20) is None
    assert next_trigger(_run("failed", [{"id": "e2", "detail": "again"}]), fresh, settings, 80) == (
        "command_error",
        "again",
    )
    failed = seed_state(_run("running"), startup=False)
    failed.failed_reported = True
    assert next_trigger(_run("failed", [{"id": "e9", "detail": "boom"}]), failed, settings, 10)[0] == "command_error"
    failed.reported_error_ids.add("e9")
    assert next_trigger(_run("failed"), failed, settings, 10) is None
    recovery = seed_state(_run("running"), startup=False)
    assert next_trigger(_run("awaiting-recovery"), recovery, settings, 10) == ("error_recovery", None)


def test_choose_and_prune():
    settings = ClipSettings(pre_error_seconds=20, post_error_seconds=0, segment_seconds=10)
    segments = [(f"seg{i}", 900 + i * 10) for i in range(6)]
    # The newest segment is still being written (age 5s < 10s), so it is left out.
    chosen = choose_segments(segments, 955, settings, drop_active=True)
    assert chosen == ["seg2", "seg3", "seg4"]
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        old = root / "old"
        new = root / "new"
        old.mkdir()
        new.mkdir()
        os.utime(old, (1, 1))
        os.utime(new, (2, 2))
        (root / "_recordings").mkdir()
        prune_old_clips(root, 1)
        assert not old.exists()
        assert new.exists()
        assert (root / "_recordings").is_dir()


def test_watcher_records_new_errors_only():
    with tempfile.TemporaryDirectory() as raw:
        recorder = _Recorder()
        watcher = _watcher(raw, recorder)
        running = _run("running", [{"id": "e1", "detail": "already"}])
        watcher.handle(running, 10)
        assert watcher.incidents == []
        assert watcher.state.reported_error_ids == {"e1"}
        assert "start" in recorder.events
        watcher.handle(running, 100)
        assert watcher.incidents == []
        watcher.handle(_run("running", [{"id": "e1"}, {"id": "e2", "detail": "dropped"}]), 200)
        assert watcher.incidents == [("command_error", "dropped", running["id"])]
        watcher.handle(_run("succeeded"), 210)
        assert watcher.state.finished
        assert watcher.incidents == [("command_error", "dropped", running["id"])]
        assert "cleanup" in recorder.events


def test_recovery_then_resume():
    with tempfile.TemporaryDirectory() as raw:
        recorder = _Recorder()
        watcher = _watcher(raw, recorder)
        watcher.handle(None, 0)
        watcher.handle(_run("running"), 10)
        watcher.handle(_run("awaiting-recovery"), 20)
        assert watcher.incidents == [("error_recovery", None, "abcdef1234567890")]
        assert watcher.paused
        watcher.handle(_run("awaiting-recovery"), 30)
        assert recorder.events[-1] == "stop"
        watcher.handle(_run("running"), 40)
        assert watcher.paused is False
        assert watcher.state.recovery_reported is False
        assert "start" in recorder.events


def test_stream_backoff():
    dying = _Dying()
    supervisor = RecorderSupervisor("abr1", dying)
    for tick in (10, 11, 12, 13):
        supervisor.ensure(tick)
    assert dying.starts == 4
    assert supervisor.stream_ok is False
    supervisor.ensure(14)
    assert dying.starts == 4
    supervisor.ensure(14 + STREAM_RETRY_BACKOFF)
    assert dying.starts == 5
    healthy = _Recorder()
    supervisor = RecorderSupervisor("abr1", healthy)
    supervisor.ensure(0)
    assert healthy.running
    supervisor.fails = 2
    supervisor.ensure(4)
    assert supervisor.fails == 0
    assert supervisor.stream_ok


def test_save_clip():
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        old = root / "previous"
        old.mkdir()
        os.utime(old, (1, 1))
        watcher = RobotWatcher(
            "abr1",
            "10.0.0.8",
            _settings(max_clips=1),
            root,
            root / "work",
            threading.Event(),
            client=SimpleNamespace(protocol_name=lambda _protocol_id: "Soak"),
            recorder=_Recorder(),
        )
        previous_logs = incident.fetch_logs
        incident.fetch_logs = lambda ip, dest: str(Path(dest) / "logs.zip")
        try:
            saved = watcher.save_clip(
                _run("failed", [{"id": "e1", "detail": "boom"}]),
                "run_failed",
                "boom",
                background=False,
            )
        finally:
            incident.fetch_logs = previous_logs
        meta = json.loads((saved / "incident.json").read_text())
        assert meta["robot"] == "abr1"
        assert meta["robot_ip"] == "10.0.0.8"
        assert meta["protocol_name"] == "Soak"
        assert meta["reason"] == "run_failed"
        assert meta["clip_path"].endswith(".mp4")
        assert Path(meta["clip_path"]).is_file()
        assert meta["log_zip"].endswith("logs.zip")
        assert "analysis" not in meta
        assert not (saved / "analysis.md").exists()
        assert not old.exists()


def test_clip_dir_is_under_repo():
    old_repo = os.environ.get("ABR_REPO")
    try:
        with tempfile.TemporaryDirectory() as raw:
            repo = Path(raw)
            os.environ["ABR_REPO"] = str(repo)
            saved, work = video_dirs()
            assert saved == (repo / "abr_videos").resolve()
            assert work == saved / "_recordings"
            assert saved.is_absolute()
    finally:
        if old_repo is None:
            os.environ.pop("ABR_REPO", None)
        else:
            os.environ["ABR_REPO"] = old_repo


def test_clip_settings_and_missing_ffmpeg():
    old = os.environ.get("ABR_CLIP_PRE_S")
    os.environ["ABR_CLIP_PRE_S"] = "15"
    try:
        assert clip_settings().pre_error_seconds == 15
    finally:
        if old is None:
            os.environ.pop("ABR_CLIP_PRE_S", None)
        else:
            os.environ["ABR_CLIP_PRE_S"] = old

    previous = service.shutil.which
    service.shutil.which = lambda _name: None
    try:
        with tempfile.TemporaryDirectory() as raw:
            before = {thread.name for thread in threading.enumerate()}
            service.serve(Path(raw), threading.Event(), robots=[("abr1", "10.0.0.1")])
            started = {thread.name for thread in threading.enumerate()} - before
            assert not any(name.startswith("watch-") for name in started)
        try:
            service.main([])
        except SystemExit as exc:
            assert "ffmpeg" in str(exc)
        else:
            raise AssertionError("main should exit when ffmpeg is missing")
    finally:
        service.shutil.which = previous


def test_server_starts_monitor():
    from fastapi.testclient import TestClient

    from abr_orchestrator.api import app

    seen = []
    previous = service.serve

    def fake(state, stop, robots=None):
        seen.append(Path(state))
        stop.wait(5)

    service.serve = fake
    keys = ("ABR_STATE_DIR", "ABR_ROBOT_POLL", "ABR_EMBED_RUNNER", "ABR_VIDEO_MONITOR", "OPENAI_API_KEY")
    old = {key: os.environ.get(key) for key in keys}
    try:
        with tempfile.TemporaryDirectory() as raw:
            os.environ["ABR_STATE_DIR"] = raw
            os.environ["ABR_ROBOT_POLL"] = "0"
            os.environ["ABR_EMBED_RUNNER"] = "0"
            os.environ["ABR_VIDEO_MONITOR"] = "1"
            os.environ["OPENAI_API_KEY"] = "test-not-a-secret"
            with TestClient(app) as client:
                assert client.get("/api/health").status_code == 200
                assert seen == [Path(raw)]
        seen.clear()
        with tempfile.TemporaryDirectory() as raw:
            os.environ["ABR_STATE_DIR"] = raw
            os.environ["ABR_VIDEO_MONITOR"] = "0"
            with TestClient(app) as client:
                assert client.get("/api/health").status_code == 200
                assert seen == []
    finally:
        service.serve = previous
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def main():
    test_video_disabled()
    test_fleet_and_stream()
    test_triggers_and_startup()
    test_choose_and_prune()
    test_watcher_records_new_errors_only()
    test_recovery_then_resume()
    test_stream_backoff()
    test_save_clip()
    test_clip_dir_is_under_repo()
    test_clip_settings_and_missing_ffmpeg()
    test_server_starts_monitor()
    print("ok")


if __name__ == "__main__":
    main()
