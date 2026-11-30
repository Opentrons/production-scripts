"""python tests/test_automations.py"""

import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abr_runner
from abr_runner import automations, runner


def test_cron():
    monday_8 = datetime(2026, 11, 2, 8, 0)
    assert automations.cron_matches("0 8 * * 1-5", monday_8)
    assert not automations.cron_matches("0 8 * * 1-5", datetime(2026, 11, 1, 8, 0))  # Sunday
    assert automations.cron_matches("*/15 * * * *", datetime(2026, 11, 2, 9, 45))
    assert not automations.cron_matches("*/15 * * * *", datetime(2026, 11, 2, 9, 50))
    assert automations.cron_matches("0 0 * * 7", datetime(2026, 11, 1, 0, 0))  # 7 is Sunday too
    # Both day fields restricted: the 1st of the month OR a Monday.
    assert automations.cron_matches("0 8 1 * 1", monday_8)
    assert automations.cron_matches("0 8 1 * 1", datetime(2026, 12, 1, 8, 0))
    assert not automations.cron_matches("0 8 1 * 1", datetime(2026, 12, 2, 8, 0))
    assert automations.next_fire("0 8 * * 1-5", datetime(2026, 11, 6, 9, 0)) == datetime(2026, 11, 9, 8, 0)
    assert automations.next_fire("30 6 1 1 *", datetime(2026, 11, 6)) == datetime(2027, 1, 1, 6, 30)
    for bad in ("", "* * * *", "60 * * * *", "a * * * *", "*/0 * * * *", "5-1 * * * *"):
        try:
            automations.parse_cron(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} parsed")


def _body(**extra):
    return {"name": "Nightly", "robots": ["abr5", "abr6"], "mode": "12/7", "start": "next", **extra}


def test_save_and_validate(tmp: Path):
    abr_runner.init(tmp)
    rtp = {"abr5": {"MiSeq Library Preparation Protocol": {"dot_bottom": 0.3, "deactivate_modules": False}}}
    saved = automations.save_automation(tmp, _body(cron="0 8 * * 1-5", rtp=rtp), by="me", owner="me")
    assert saved["robots"] == ["abr5", "abr6"] and saved["rtp"] == rtp and saved["next_run"]
    for bad in (
        {"name": ""},
        {"robots": []},
        {"robots": ["nope"]},
        {"release_robots": ["abr1"]},
        {"mode": "1/7"},
        {"cron": "every day"},
        {"rtp": {"abr1": {"P": {"x": 1}}}},
        {"rtp": {"abr5": {"P": {"x": [1]}}}},
    ):
        try:
            automations.save_automation(tmp, _body(**bad), owner="me")
        except ValueError:
            continue
        raise AssertionError(f"{bad} saved")
    edited = automations.save_automation(tmp, _body(name="Renamed", enabled=False), saved["automation_id"], owner="me")
    assert edited["name"] == "Renamed" and not edited["enabled"] and edited["next_run"] is None
    assert automations.list_automations(tmp, owner="you") == []
    for denied in (
        lambda: automations.get_automation(tmp, saved["automation_id"], owner="you"),
        lambda: automations.save_automation(tmp, _body(), saved["automation_id"], owner="you"),
        lambda: automations.delete_automation(tmp, saved["automation_id"], owner="you"),
    ):
        try:
            denied()
        except LookupError:
            continue
        raise AssertionError("reached someone else's automation")
    automations.delete_automation(tmp, saved["automation_id"], owner="me")
    assert automations.list_automations(tmp, owner="me") == []


def test_fire_and_tick(tmp: Path):
    abr_runner.init(tmp)
    rtp = {"abr5": {"MiSeq": {"dot_bottom": 0.3}}}
    auto = automations.save_automation(tmp, _body(cron="0 8 * * *", rtp=rtp), owner="me")
    monday_8 = datetime(2026, 11, 2, 8, 0)
    assert automations.tick(tmp, monday_8) == 1
    assert automations.tick(tmp, monday_8) == 0, "fires once a minute"
    runs = {run["script_id"]: run for run in abr_runner.query_runs(tmp)["runs"]}
    assert json.loads(runs["abr5"]["params"]) == {"mode": "12/7", "start": "next", "rtp": rtp["abr5"]}
    assert json.loads(runs["abr6"]["params"]) == {"mode": "12/7", "start": "next"}
    assert runs["abr5"]["requested_by"] == "automation Nightly"
    # Both drivers are queued, so the next morning skips them instead of queuing twice.
    assert automations.fire(tmp, automations.get_automation(tmp, auto["automation_id"], owner="me")) == {"abr5": None, "abr6": None}
    assert len(abr_runner.query_runs(tmp)["runs"]) == 2


def test_release(tmp: Path):
    abr_runner.init(tmp)
    auto = automations.save_automation(tmp, _body(release_robots=["abr6"]), owner="me")
    old = automations.flex_releases
    tags = ["v10.1.0"]
    automations.flex_releases = lambda: [{"tag_name": tag} for tag in tags]
    try:
        automations._release.update(at=None, tag=None)
        assert automations.tick(tmp) == 0, "the first release seen is the baseline"
        assert automations.get_automation(tmp, auto["automation_id"], owner="me")["release_tag"] == "v10.1.0"
        tags.insert(0, "v10.2.0")
        automations._release["at"] = None
        assert automations.tick(tmp) == 1
        (run,) = abr_runner.query_runs(tmp)["runs"]
        assert run["script_id"] == "abr6" and json.loads(run["params"])["release"] == "v10.2.0"
        assert automations.tick(tmp) == 0
        # Turning the add-on off and on again starts from the newest release then.
        automations.save_automation(tmp, _body(), auto["automation_id"], owner="me")
        assert automations.get_automation(tmp, auto["automation_id"], owner="me")["release_tag"] is None
    finally:
        automations.flex_releases = old
    assert runner.version_key("v10.2.0-alpha.5") < runner.version_key("10.2.0") < runner.version_key("v10.2.1")
    assert runner.version_key("v10.2.0-alpha.10") > runner.version_key("v10.2.0-alpha.9")


def test_env_params(tmp: Path):
    abr_runner.init(tmp)
    probe = "import os, sys; print(sys.argv[1:], os.environ.get('ABR_RTP'), os.environ.get('ABR_RELEASE'))"
    abr_runner.upsert_script(
        tmp, "probe", [sys.executable, "-c", probe], workdir=str(tmp), params_schema=runner._DRIVER_SCHEMA
    )
    run_id = abr_runner.enqueue(tmp, "probe", {"mode": "24/7", "start": "forward", "rtp": {"P": {"x": 1}}, "release": "v1.0.0"})
    abr_runner.execute(tmp, abr_runner.claim(tmp)["run_id"])
    out = (Path(abr_runner.get_run(tmp, run_id)["run_dir"]) / "stdout.log").read_text().strip()
    assert out == """['24/7', 'forward'] {"P": {"x": 1}} v1.0.0""", out


def main():
    test_cron()
    print("test_cron")
    with tempfile.TemporaryDirectory() as raw:
        for fn in (test_save_and_validate, test_fire_and_tick, test_release, test_env_params):
            path = Path(raw) / fn.__name__
            path.mkdir()
            fn(path)
            print(fn.__name__)
    print("ok")


if __name__ == "__main__":
    main()
