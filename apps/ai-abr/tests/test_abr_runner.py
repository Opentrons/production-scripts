"""python tests/test_abr_runner.py"""

import os
import sqlite3
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abr_runner
from abr_runner import runner


class _Env:
    def __init__(self, **values):
        self.values = values

    def __enter__(self):
        self.old = {key: os.environ.get(key) for key in self.values}
        for key, value in self.values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)

    def __exit__(self, *exc):
        for key, value in self.old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        runner.hook_caller = None


def _events(state: Path, run_id: str) -> list[str]:
    con = sqlite3.connect(state / "registry.db")
    try:
        return [row[0] for row in con.execute("SELECT type FROM run_events WHERE run_id=?", (run_id,))]
    finally:
        con.close()


def _invocations(state: Path, run_id: str) -> list[str]:
    con = sqlite3.connect(state / "registry.db")
    try:
        return [
            row[0]
            for row in con.execute(
                "SELECT agent FROM agent_invocations WHERE run_id=? ORDER BY id",
                (run_id,),
            )
        ]
    finally:
        con.close()


def test_signature():
    one = abr_runner.error_signature(
        "boom at 2026-01-01T00:00:00Z id 11111111-1111-1111-1111-111111111111 n=3 ?x=1"
    )
    two = abr_runner.error_signature(
        "boom at 2026-08-02T05:06:07Z id 22222222-2222-4222-8222-222222222222 n=9 ?x=2"
    )
    assert one == two
    assert one != abr_runner.error_signature("different failure")


def test_success_and_catalog(tmp: Path):
    abr_runner.init(tmp)
    assert len(abr_runner.list_scripts(tmp)) == 10
    try:
        abr_runner.enqueue(tmp, "nope")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
    try:
        abr_runner.enqueue(tmp, "abr1", {"mode": "6/7"})
        raise AssertionError("expected bad mode")
    except ValueError:
        pass
    shift_run = abr_runner.get_run(tmp, abr_runner.enqueue(tmp, "abr1", {"mode": "12/7"}))
    assert runner._argv(shift_run)[-2:] == ["abr1", "12/7"]
    abr_runner.request_cancel(tmp, shift_run["run_id"])
    resume_run = abr_runner.get_run(tmp, abr_runner.enqueue(tmp, "abr1", {"start": "resume"}))
    assert runner._argv(resume_run)[-3:] == ["abr1", "24/7", "resume"]
    next_run = abr_runner.get_run(tmp, abr_runner.enqueue(tmp, "abr1", {"start": "next"}))
    assert runner._argv(next_run)[-3:] == ["abr1", "24/7", "next"]
    abr_runner.request_cancel(tmp, resume_run["run_id"])
    abr_runner.request_cancel(tmp, next_run["run_id"])
    abr_runner.upsert_script(tmp, "echo", [sys.executable, "-c", "print('hello')"], workdir=str(tmp))
    try:
        abr_runner.enqueue(tmp, "echo", {"x": 1})
        raise AssertionError("expected bad params")
    except ValueError:
        pass
    run_id = abr_runner.enqueue(tmp, "echo", requested_by="test")
    assert abr_runner.claim(tmp)["run_id"] == run_id
    done = abr_runner.execute(tmp, run_id)
    assert done["status"] == "succeeded"
    assert done["exit_code"] == 0
    assert "hello" in (Path(done["run_dir"]) / "stdout.log").read_text()
    assert (Path(done["run_dir"]) / "run.json").exists()


def test_failure_signature(tmp: Path):
    abr_runner.init(tmp)
    code = "import sys; sys.stderr.write('boom %s\\n' % sys.argv[-1]); sys.exit(1)"
    abr_runner.upsert_script(
        tmp,
        "fail",
        [sys.executable, "-c", code],
        workdir=str(tmp),
        params_schema={
            "type": "object",
            "properties": {"n": {"type": "string"}},
            "additionalProperties": False,
        },
    )
    sigs = []
    for n in ("3", "9"):
        run_id = abr_runner.enqueue(tmp, "fail", {"n": n}, requested_by="test")
        abr_runner.claim(tmp)
        done = abr_runner.execute(tmp, run_id)
        assert done["status"] == "failed"
        sigs.append(done["error_signature"])
    assert sigs[0] == sigs[1]
    assert len(abr_runner.find_by_error_signature(tmp, sigs[0])) == 2


def test_metrics(tmp: Path):
    abr_runner.init(tmp)
    code = (
        "import json,os; from pathlib import Path;"
        "Path(os.environ['ABR_RUN_DIR'],'run_log.json').write_text(json.dumps({"
        "'commands':[{},{}],'errors':[{}],"
        "'startedAt':'2026-10-06T00:00:00+00:00',"
        "'completedAt':'2026-10-06T00:01:00+00:00'}))"
    )
    abr_runner.upsert_script(tmp, "metrics", [sys.executable, "-c", code], workdir=str(tmp))
    run_id = abr_runner.enqueue(tmp, "metrics", requested_by="test")
    abr_runner.claim(tmp)
    abr_runner.execute(tmp, run_id)
    metrics = abr_runner.get_metrics(tmp, [run_id])[run_id]
    assert metrics["command_count"] == 2
    assert metrics["error_count"] == 1
    assert metrics["duration_s"] == 60
    trend = abr_runner.metric_trend(tmp, "metrics", "command_count", "2020-01-01")
    assert trend and trend[-1]["value"] == 2


def test_run_stats(tmp: Path, driver_run_id: str):
    out = "MemTotal:        3900000 kB\nMemAvailable:    2900000 kB\nVmRSS:\t  204800 kB\n"
    real = runner.subprocess.run
    runner.subprocess.run = lambda *a, **k: runner.subprocess.CompletedProcess(a, 0, out, "")
    try:
        sample = runner.robot_memory("10.0.0.1")
    finally:
        runner.subprocess.run = real
    assert sample == {"mem_total_kb": 3900000, "mem_available_kb": 2900000, "server_rss_kb": 204800}

    ip = "10.14.19.66"
    for avail, rss in ((2900000, 204800), (2800000, 307200), (2850000, 256000)):
        runner.record_memory_sample(tmp, ip, "hand", {"mem_total_kb": 3900000, "mem_available_kb": avail, "server_rss_kb": rss})
    run = {
        "id": "hand", "robotStatus": "succeeded", "protocolName": "Illumina", "protocolId": "p1",
        "createdAt": "2026-10-06T12:00:00Z", "startedAt": "2026-10-06T12:02:00Z",
        "completedAt": "2026-10-06T13:02:00Z", "errors": [{"id": "e"}], "hasEverEnteredErrorRecovery": True,
    }
    abr_runner.record_run_stats(tmp, ip, run, "recovered", health={"api_version": "10.1.0"}, command_count=900)
    row = abr_runner.query_outcomes(tmp, robot_ip=ip)[0]
    assert row["source"] == "detected" and row["outcome"] == "recovered" and row["robot_name"] == "abr4"
    assert row["protocol_name"] == "Illumina" and row["leg"] is None and row["api_version"] == "10.1.0"
    assert row["setup_s"] == 120 and row["duration_s"] == 3600 and row["command_count"] == 900
    assert row["error_count"] == 1 and row["error_recovery"] == 1 and row["mem_samples"] == 3
    assert (row["mem_used_start_mb"], row["mem_used_peak_mb"], row["mem_used_end_mb"]) == (976.6, 1074.2, 1025.4)
    assert (row["server_rss_start_mb"], row["server_rss_peak_mb"], row["server_rss_end_mb"]) == (200, 300, 250)
    assert abr_runner.recorded_stats(tmp, ip) == {"hand"}

    # The driver recorded r1 first; the poller adds stats without taking its outcome or leg.
    ip = "10.14.19.71"
    driven = {"id": "r1", "status": "failed", "protocolName": "Omega HDQ (metadata)",
              "startedAt": "2026-10-06T12:00:00Z", "completedAt": "2026-10-06T12:30:00Z"}
    abr_runner.record_run_stats(tmp, ip, driven, "error")
    row = abr_runner.query_outcomes(tmp, robot_ip=ip)[0]
    assert row["source"] == "driver" and row["outcome"] == "error" and row["leg"] == "forward"
    assert row["protocol_name"] == "Omega" and row["driver_run_id"] == driver_run_id
    assert row["duration_s"] == 1800 and row["mem_samples"] == 0 and row["mem_used_peak_mb"] is None


def test_protocol_outcomes(tmp: Path):
    abr_runner.init(tmp)
    run_id = abr_runner.enqueue(tmp, "abr7", requested_by="test")
    health = {"api_version": "9.1.2", "system_version": "v1.2", "robot_serial": "FLX1"}
    robot_run = {"id": "r1", "status": "succeeded", "startedAt": "s", "completedAt": "c"}
    abr_runner.record_outcome(
        tmp, "10.14.19.71", "completed", protocol_name="Omega", leg="forward",
        driver_run_id=run_id, health=health, robot_run=robot_run,
    )
    abr_runner.record_outcome(tmp, "10.14.19.71", "error", health=health, robot_run=robot_run)
    abr_runner.record_outcome(tmp, "10.14.19.73", "completed", health={"api_version": "9.2.0"})
    rows = abr_runner.query_outcomes(tmp, robot_ip="10.14.19.71")
    assert len(rows) == 1
    assert rows[0]["outcome"] == "error" and rows[0]["protocol_name"] == "Omega"
    assert rows[0]["api_version"] == "9.1.2" and rows[0]["driver_run_id"] == run_id
    assert [row["robot_ip"] for row in abr_runner.query_outcomes(tmp, software="9.2")] == ["10.14.19.73"]
    versions = {(row["robot_ip"], row["api_version"]): row["outcomes"] for row in abr_runner.outcome_versions(tmp)}
    assert versions == {("10.14.19.71", "9.1.2"): 1, ("10.14.19.73", "9.2.0"): 1}

    test_run_stats(tmp, run_id)

    match = runner.version_matches
    for version in ("10.1.0-alpha.6", "10.1.0a6", "v10.1.0-alpha.6", "10.1-alpha.6"):
        assert match("10.1 alpha 6", version), version
    for version in ("10.1.0-alpha.16", "10.1.0-alpha.5", "10.2.1-alpha.6", "10.1.0", "10.11.0-alpha.6", None):
        assert not match("10.1 alpha 6", version), version
    assert match("10.1", "10.1.0-alpha.6") and match("10.1", "10.1.3")
    assert not match("10.1", "10.2.1") and not match("10.1", "10.10.0")


def test_timeout(tmp: Path):
    with _Env(ABR_POLL_S=0.05, ABR_TERM_WAIT_S=2):
        abr_runner.init(tmp)
        abr_runner.upsert_script(
            tmp, "slow", [sys.executable, "-c", "import time; time.sleep(30)"], timeout_s=1, workdir=str(tmp)
        )
        run_id = abr_runner.enqueue(tmp, "slow", requested_by="test")
        abr_runner.claim(tmp)
        done = abr_runner.execute(tmp, run_id)
        assert done["status"] == "timed_out"


def test_cancel_kills_group(tmp: Path):
    with _Env(ABR_POLL_S=0.05, ABR_TERM_WAIT_S=8):
        abr_runner.init(tmp)
        code = (
            "import os,subprocess,time,pathlib;"
            "p=subprocess.Popen(['sleep','60']);"
            "pathlib.Path(os.environ['ABR_RUN_DIR']).joinpath('child').write_text(str(p.pid));"
            "time.sleep(60)"
        )
        abr_runner.upsert_script(tmp, "grp", [sys.executable, "-c", code], timeout_s=60, workdir=str(tmp))
        run_id = abr_runner.enqueue(tmp, "grp", requested_by="test")
        abr_runner.claim(tmp)

        def _run():
            abr_runner.execute(tmp, run_id)

        thread = threading.Thread(target=_run)
        thread.start()
        started = time.monotonic()
        child = None
        for _ in range(100):
            path = Path(abr_runner.get_run(tmp, run_id)["run_dir"]) / "child"
            if path.exists():
                child = int(path.read_text())
                break
            time.sleep(0.05)
        assert child
        abr_runner.request_cancel(tmp, run_id, "test")
        thread.join(10)
        assert not thread.is_alive()
        done = abr_runner.get_run(tmp, run_id)
        assert done["status"] == "cancelled"
        assert time.monotonic() - started < 4
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            pass
        else:
            raise AssertionError(f"child {child} still alive")


def test_one_robot_at_a_time(tmp: Path):
    abr_runner.init(tmp)
    for script_id in ("left", "right"):
        abr_runner.upsert_script(tmp, script_id, [sys.executable, "-c", "pass"], tags=["ip:10.0.0.1"], workdir=str(tmp))
        abr_runner.enqueue(tmp, script_id, requested_by="test")
    first = abr_runner.claim(tmp)
    assert first["script_id"] in ("left", "right")
    assert abr_runner.claim(tmp) is None


def test_max_concurrent(tmp: Path):
    with _Env(ABR_MAX_CONCURRENT=1):
        abr_runner.init(tmp)
        abr_runner.enqueue(tmp, "abr1", requested_by="test")
        abr_runner.enqueue(tmp, "abr5", requested_by="test")
        assert abr_runner.claim(tmp) is not None
        assert abr_runner.claim(tmp) is None


def test_disk_guard(tmp: Path):
    with _Env(ABR_MAX_DISK_PCT=0):
        abr_runner.init(tmp)
        run_id = abr_runner.enqueue(tmp, "abr1", requested_by="test")
        assert abr_runner.claim(tmp) is None
        assert "resource_wait" in _events(tmp, run_id)
        assert abr_runner.get_run(tmp, run_id)["status"] == "queued"


def test_recover_and_hooks_once(tmp: Path):
    calls = []

    def _hook(agent, run):
        calls.append((agent, run["run_id"]))
        return agent

    with _Env(ABR_HOOKS="1"):
        runner.hook_caller = _hook
        abr_runner.init(tmp)
        abr_runner.upsert_script(tmp, "boom", [sys.executable, "-c", "import sys; sys.exit(2)"], workdir=str(tmp))
        run_id = abr_runner.enqueue(tmp, "boom", requested_by="test")
        abr_runner.claim(tmp)
        abr_runner.execute(tmp, run_id)
        assert _invocations(tmp, run_id) == ["summary", "error_jira"]
        abr_runner.fire_hooks(tmp, run_id)
        assert calls == [("summary", run_id), ("error_jira", run_id)]

        abr_runner.upsert_script(tmp, "nap", [sys.executable, "-c", "import time; time.sleep(30)"], workdir=str(tmp))
        stale = abr_runner.enqueue(tmp, "nap", requested_by="test")
        abr_runner.claim(tmp)
        con = sqlite3.connect(tmp / "registry.db")
        con.execute("UPDATE runs SET pid=? WHERE run_id=?", (2_000_000_000, stale))
        con.commit()
        con.close()
        assert abr_runner.recover(tmp) == [stale]
        assert abr_runner.get_run(tmp, stale)["status"] == "crashed"
        assert _invocations(tmp, stale) == ["summary", "error_jira"]
        abr_runner.recover(tmp)
        assert _invocations(tmp, stale) == ["summary", "error_jira"]


def test_hooks_off(tmp: Path):
    calls = []
    runner.hook_caller = lambda agent, run: calls.append(agent)
    try:
        abr_runner.init(tmp)
        abr_runner.upsert_script(tmp, "ok", [sys.executable, "-c", "raise SystemExit(0)"], workdir=str(tmp))
        run_id = abr_runner.enqueue(tmp, "ok", requested_by="test")
        abr_runner.claim(tmp)
        abr_runner.execute(tmp, run_id)
        assert calls == []
        assert _invocations(tmp, run_id) == []
    finally:
        runner.hook_caller = None


def test_schedule(tmp: Path):
    abr_runner.init(tmp)
    abr_runner.upsert_script(tmp, "once", [sys.executable, "-c", "raise SystemExit(0)"], workdir=str(tmp))
    schedule_id = abr_runner.add_schedule(tmp, "once", 0)
    assert abr_runner.tick(tmp) == 1
    assert abr_runner.tick(tmp) == 0
    run_id = abr_runner.query_runs(tmp, script_id="once")["runs"][0]["run_id"]
    abr_runner.request_cancel(tmp, run_id, "test")
    assert abr_runner.get_run(tmp, run_id)["status"] == "cancelled"
    assert abr_runner.list_schedules(tmp)[0]["enabled"] == 0
    assert abr_runner.tick(tmp) == 0
    abr_runner.set_schedule(tmp, schedule_id, True)
    assert abr_runner.tick(tmp) == 1


def test_serve(tmp: Path):
    abr_runner.init(tmp)
    abr_runner.upsert_script(tmp, "fast", [sys.executable, "-c", "print(1)"], workdir=str(tmp))
    run_id = abr_runner.enqueue(tmp, "fast", requested_by="test")
    stop = threading.Event()
    thread = threading.Thread(target=abr_runner.serve, args=(tmp, stop, 0.05))
    thread.start()
    try:
        for _ in range(100):
            if abr_runner.get_run(tmp, run_id)["status"] == "succeeded":
                break
            time.sleep(0.05)
        assert abr_runner.get_run(tmp, run_id)["status"] == "succeeded"
    finally:
        stop.set()
        thread.join(5)
    assert not thread.is_alive()


def main():
    import tempfile

    test_signature()
    with tempfile.TemporaryDirectory() as raw:
        base = Path(raw)
        for fn in (
            test_success_and_catalog,
            test_failure_signature,
            test_metrics,
            test_protocol_outcomes,
            test_timeout,
            test_cancel_kills_group,
            test_one_robot_at_a_time,
            test_max_concurrent,
            test_disk_guard,
            test_recover_and_hooks_once,
            test_hooks_off,
            test_schedule,
            test_serve,
        ):
            path = base / fn.__name__
            path.mkdir()
            fn(path)
            print(fn.__name__)
    print("ok")


if __name__ == "__main__":
    main()
