"""python tests/test_drivers.py"""

import asyncio
import builtins
import importlib
import os
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["ABR_STATE_DIR"] = tempfile.mkdtemp()

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from utils import launch as launch_mod
from utils import checkpoint, soak

DRIVERS = sorted(p.stem for p in (ROOT / "protocol_runs").glob("*.py") if p.stem != "__init__")
OUTCOMES = ["completed", "error", "error", "completed", "completed", "error"]


class _Done(Exception):
    pass


class _Boom(Exception):
    pass


def _drive(name, hours=None, clock=None, start=None, outcomes=OUTCOMES, on_run_screen=True, fail_launch=None):
    mod = importlib.import_module(f"protocol_runs.{name}")
    events = []

    @asynccontextmanager
    async def connect(ip, reset_first=True):
        events.append(("connect", ip, reset_first))
        yield object()

    class Launch:
        def __init__(self, page, protocol_name, *_args, **_kwargs):
            self.protocol_name = protocol_name
            self.step = None

        async def run(self):
            if sum(e[0] == "launch" for e in events) == len(outcomes):
                raise _Done
            if fail_launch == self.protocol_name:
                self.step = "Start run"
                raise _Boom("no Start run")
            events.append(("launch", self.protocol_name))
            if clock is not None:
                clock[0] += 5 * 3600

    async def wait_for_run_outcome(page, *args, **kwargs):
        assert not args and not kwargs, f"{name} passes a timeout to wait_for_run_outcome"
        seen = sum(e[0] == "outcome" for e in events)
        if seen == len(outcomes):
            raise _Done
        outcome = outcomes[seen]
        events.append(("outcome", outcome))
        return outcome

    async def reset(page):
        events.append(("reset",))

    async def run_screen(page):
        return on_run_screen

    async def file_jira(ip):
        events.append(("jira", ip))

    def start_summary_agent(ip, protocol_name=None):
        events.append(("summary", protocol_name))

    def no_input(*_args):
        raise AssertionError(f"{name} asks for input")

    mod.Launch = Launch
    soak.connect, soak.wait_for_run_outcome, soak.reset, soak.on_run_screen = connect, wait_for_run_outcome, reset, run_screen
    soak.agent_runner.file_jira = file_jira
    soak.agent_runner.start_summary_agent = start_summary_agent
    real_input, builtins.input = builtins.input, no_input
    try:
        asyncio.run(mod.run(hours, start))
    except (_Done, _Boom):
        pass
    except soak.RecoveryPause as exc:
        events.append(("paused", str(exc)))
    finally:
        builtins.input = real_input
    return mod, events


def _clear(ip):
    checkpoint.checkpoint_path(ip).unlink(missing_ok=True)


def test_every_driver_runs_the_same_loop():
    for name in DRIVERS:
        mod, events = _drive(name)
        ip = mod.ROBOT_IP
        expected = [("connect", ip, True)]
        for i, outcome in enumerate(OUTCOMES):
            protocol = mod.START_PROTOCOL if i % 2 == 0 else mod.REVERSE_PROTOCOL
            expected.append(("launch", protocol))
            expected.append(("outcome", outcome))
            expected.append(("jira", ip) if outcome == "error" else ("summary", protocol))
            expected.append(("reset",))
        assert events == expected, f"{name}:\n{events}\n!=\n{expected}"


def test_runner_catalog_matches_the_drivers():
    from abr_runner.runner import CATALOG, ROBOTS

    drivers = {name: importlib.import_module(f"protocol_runs.{name}").ROBOT_IP for name in DRIVERS}
    assert dict(CATALOG) == drivers
    assert all(ROBOTS.get(name, ip) == ip for name, ip in drivers.items()), "ROBOTS disagrees with a driver"


def test_twelve_hour_shift_stops_before_a_protocol_that_would_overrun():
    from utils import shift

    real_durations, real_monotonic = shift.past_durations, shift.monotonic
    clock = [0.0]
    shift.monotonic = lambda: clock[0]
    shift.past_durations = lambda ip, protocol: [4 * 3600, 5 * 3600, 6 * 3600]
    try:
        for name in DRIVERS:
            clock[0] = 0.0
            mod, events = _drive(name, hours=12, clock=clock)
            launched = [e[1] for e in events if e[0] == "launch"]
            # 5h each: two fit in 12h, the third would end at 15h.
            assert launched == [mod.START_PROTOCOL, mod.REVERSE_PROTOCOL], f"{name}: {launched}"
    finally:
        shift.past_durations, shift.monotonic = real_durations, real_monotonic


def test_shift_without_history_runs_while_time_is_left():
    from utils import shift

    real_durations, real_monotonic = shift.past_durations, shift.monotonic
    clock = [0.0]
    shift.monotonic = lambda: clock[0]

    def unreachable(ip, protocol):
        raise OSError("no route")

    shift.past_durations = unreachable
    try:
        window = shift.Shift("10.0.0.1", 12)
        assert asyncio.run(window.fits("x"))
        clock[0] = 12 * 3600
        assert not asyncio.run(window.fits("x"))
        assert asyncio.run(shift.Shift("10.0.0.1").fits("x"))
    finally:
        shift.past_durations, shift.monotonic = real_durations, real_monotonic


def test_next_starts_the_protocol_that_did_not_run_last():
    import requests

    mod = importlib.import_module("protocol_runs.abr2")
    seen = {"name": mod.START_PROTOCOL}

    def fake_get(ip, path):
        assert ip == mod.ROBOT_IP
        if path.startswith("/runs"):
            return {"data": [{"protocolId": "p1"}]}
        return {"data": {"metadata": {"protocolName": seen["name"]}}}

    real_get, real_leg = soak._robot_get, soak.leg_after_last_run
    soak._robot_get = fake_get
    try:
        assert soak.leg_after_last_run(mod.ROBOT_IP, mod.START_PROTOCOL, mod.REVERSE_PROTOCOL) == 1
        seen["name"] = mod.REVERSE_PROTOCOL
        assert soak.leg_after_last_run(mod.ROBOT_IP, mod.START_PROTOCOL, mod.REVERSE_PROTOCOL) == 0
        seen["name"] = "Something else"
        assert soak.leg_after_last_run(mod.ROBOT_IP, mod.START_PROTOCOL, mod.REVERSE_PROTOCOL) == 0

        def down(ip, path):
            raise requests.ConnectionError("no route")

        soak._robot_get = down
        assert soak.leg_after_last_run(mod.ROBOT_IP, mod.START_PROTOCOL, mod.REVERSE_PROTOCOL) == 0
    finally:
        soak._robot_get, soak.leg_after_last_run = real_get, real_leg

    soak.leg_after_last_run = lambda *_args: 1
    try:
        _, events = _drive("abr2", start="next", outcomes=["completed"])
    finally:
        soak.leg_after_last_run = real_leg
    assert events[1] == ("launch", mod.REVERSE_PROTOCOL), events


def test_resume_point():
    cp = lambda leg, phase: {"leg": leg, "phase": phase}
    assert checkpoint.resume_point(None, None) == (0, "launch")
    assert checkpoint.resume_point(cp("reverse", "run"), None) == (0, "launch")
    assert checkpoint.resume_point(None, "resume") == (0, "launch")
    assert checkpoint.resume_point(None, "reverse") == (1, "launch")
    assert checkpoint.resume_point(cp("forward", "launch"), "resume") == (0, "launch")
    assert checkpoint.resume_point(cp("forward", "run"), "resume") == (0, "run")
    # The forward run ended and was reported; the reverse is next.
    assert checkpoint.resume_point(cp("forward", "report"), "resume") == (1, "launch")
    assert checkpoint.resume_point(cp("forward", "reset"), "resume") == (1, "launch")
    assert checkpoint.resume_point(cp("reverse", "reset"), "resume") == (0, "launch")
    assert checkpoint.resume_point(cp("forward", "recovery"), "resume") == (0, "run")
    assert "without filing it again" in checkpoint.describe_resume(cp("forward", "recovery"))


def test_recovery_is_ticketed_then_stops_without_resetting():
    mod = importlib.import_module("protocol_runs.abr2")
    _clear(mod.ROBOT_IP)
    _, events = _drive("abr2", outcomes=["recovery"])
    assert events[:3] == [
        ("connect", mod.ROBOT_IP, True),
        ("launch", mod.START_PROTOCOL),
        ("outcome", "recovery"),
    ], events
    assert events[3] == ("jira", mod.ROBOT_IP), events
    assert events[4][0] == "paused" and len(events) == 5, events
    cp = checkpoint.load_checkpoint(mod.ROBOT_IP)
    assert cp["leg"] == "forward" and cp["phase"] == "recovery" and cp["outcome"] == "error", cp


def test_resume_after_recovery_waits_and_does_not_ticket_again():
    mod = importlib.import_module("protocol_runs.abr2")
    _clear(mod.ROBOT_IP)
    checkpoint.save(mod.ROBOT_IP, leg="forward", protocol=mod.START_PROTOCOL, phase="recovery")
    _, events = _drive("abr2", start="resume", outcomes=["error", "error"])
    assert events[:7] == [
        ("connect", mod.ROBOT_IP, False),
        ("outcome", "error"),
        ("reset",),
        ("launch", mod.REVERSE_PROTOCOL),
        ("outcome", "error"),
        ("jira", mod.ROBOT_IP),
        ("reset",),
    ], events


def test_resume_after_recovery_with_no_run_on_screen_tickets_the_next_error():
    mod = importlib.import_module("protocol_runs.abr2")
    _clear(mod.ROBOT_IP)
    checkpoint.save(mod.ROBOT_IP, leg="forward", protocol=mod.START_PROTOCOL, phase="recovery")
    _, events = _drive("abr2", start="resume", outcomes=["error"], on_run_screen=False)
    assert events[:5] == [
        ("connect", mod.ROBOT_IP, False),
        ("reset",),
        ("launch", mod.REVERSE_PROTOCOL),
        ("outcome", "error"),
        ("jira", mod.ROBOT_IP),
    ], events


def test_crash_at_launch_is_checkpointed_and_resumes_the_same_protocol():
    mod = importlib.import_module("protocol_runs.abr2")
    _clear(mod.ROBOT_IP)
    _drive("abr2", fail_launch=mod.START_PROTOCOL)
    cp = checkpoint.load_checkpoint(mod.ROBOT_IP)
    assert cp["leg"] == "forward" and cp["phase"] == "launch", cp
    assert cp["step"] == "Start run" and cp["error"] == "_Boom: no Start run", cp
    assert "Traceback" in cp["traceback"]
    _, events = _drive("abr2", start="resume", outcomes=["completed"])
    assert events[:2] == [("connect", mod.ROBOT_IP, True), ("launch", mod.START_PROTOCOL)], events


def test_crash_at_the_end_of_forward_resumes_with_reverse():
    mod = importlib.import_module("protocol_runs.abr2")
    _clear(mod.ROBOT_IP)
    checkpoint.save(mod.ROBOT_IP, leg="forward", protocol=mod.START_PROTOCOL, phase="reset")
    _, events = _drive("abr2", start="resume", outcomes=["completed"])
    assert events[:2] == [("connect", mod.ROBOT_IP, True), ("launch", mod.REVERSE_PROTOCOL)], events


def test_resume_mid_run_waits_without_resetting():
    mod = importlib.import_module("protocol_runs.abr2")
    _clear(mod.ROBOT_IP)
    checkpoint.save(mod.ROBOT_IP, leg="reverse", protocol=mod.REVERSE_PROTOCOL, phase="run")
    _, events = _drive("abr2", start="resume", outcomes=["error", "completed"])
    assert events[:5] == [
        ("connect", mod.ROBOT_IP, False),
        ("outcome", "error"),
        ("jira", mod.ROBOT_IP),
        ("reset",),
        ("launch", mod.START_PROTOCOL),
    ], events


def test_resume_mid_run_with_no_run_on_screen_moves_on():
    mod = importlib.import_module("protocol_runs.abr2")
    _clear(mod.ROBOT_IP)
    checkpoint.save(mod.ROBOT_IP, leg="forward", protocol=mod.START_PROTOCOL, phase="run")
    _, events = _drive("abr2", start="resume", outcomes=["completed"], on_run_screen=False)
    assert events[:3] == [("connect", mod.ROBOT_IP, False), ("reset",), ("launch", mod.REVERSE_PROTOCOL)], events


def test_missing_control_sends_screen_agents_then_retries():
    taps, goals = [], []
    visible_after = [2]  # the control appears after this many screen agents

    async def tap(page, target, timeout):
        if target == "Confirm values" and len(goals) < visible_after[0]:
            raise PlaywrightTimeoutError("not visible")
        taps.append(target if isinstance(target, str) else "locator")

    async def send_screen_agent(page, goal):
        goals.append(goal)

    class Page:
        def get_by_role(self, *_args, **_kwargs):
            return type("L", (), {"first": "locator"})()

    async def protocol_row(*_args, **_kwargs):
        return "row"

    real = launch_mod.tap, launch_mod.send_screen_agent, launch_mod.protocol_row
    launch_mod.tap, launch_mod.send_screen_agent, launch_mod.protocol_row = tap, send_screen_agent, protocol_row
    try:
        launch = launch_mod.Launch(Page(), "P", "1/1/26", apply_offsets=False, proceed_to_run=False)
        asyncio.run(launch.run())
        assert len(goals) == 2 and "'P'" in goals[0] and "Confirm values" in goals[0]
        assert taps.count("Confirm values") == 1 and launch.step is None

        goals.clear()
        visible_after[0] = 99
        launch = launch_mod.Launch(Page(), "P", "1/1/26", apply_offsets=False, proceed_to_run=False)
        try:
            asyncio.run(launch.run())
        except launch_mod.StepError as exc:
            assert "Confirm values did not appear" in str(exc)
        else:
            raise AssertionError("expected StepError")
        assert len(goals) == launch_mod.SCREEN_AGENTS_PER_STEP
        assert launch.step == "Confirm values"
    finally:
        launch_mod.tap, launch_mod.send_screen_agent, launch_mod.protocol_row = real


class _Response:
    def __init__(self, body, status=200):
        self.body, self.status_code, self.ok, self.text = body, status, status < 400, str(body)

    def json(self):
        return self.body

    def raise_for_status(self):
        if not self.ok:
            import requests

            raise requests.HTTPError(str(self.status_code))


class _Loc:
    """A fake locator named by its text, role name or pattern. Visible when its page says so."""

    def __init__(self, page, name):
        self.page, self.name = page, name

    @property
    def first(self):
        return self

    def or_(self, other):
        return _Loc(self.page, f"{self.name}|{other.name}")

    async def wait_for(self, **_kwargs):
        pass

    async def is_visible(self):
        return self.name in self.page.visible

    async def count(self):
        return int(self.name in self.page.visible)


class _Page:
    robot_ip = "10.0.0.5"

    def __init__(self, visible=(), route="#/protocols/x"):
        self.visible, self.route = set(visible), route

    def get_by_text(self, text, exact=False):
        return _Loc(self, getattr(text, "pattern", text))

    def get_by_role(self, role, name=None):
        return _Loc(self, name or role)

    async def evaluate(self, _script):
        return self.route


def _named_taps(taps):
    async def tap(page, target, timeout):
        taps.append(target if isinstance(target, str) else target.name)

    return tap


def test_rtp_values_create_the_run_instead_of_the_setup_screens():
    taps, made, routes = [], [], []
    pid = "2ccd6f79-a626-4000-83b9-25e17c95b0df"

    async def protocol_row(*_args, **_kwargs):
        return "row"

    async def goto_route(page, route):
        routes.append(route)

    real = launch_mod.tap, launch_mod.protocol_row, launch_mod.create_run, launch_mod.goto_route
    launch_mod.tap, launch_mod.protocol_row, launch_mod.goto_route = _named_taps(taps), protocol_row, goto_route
    launch_mod.create_run = lambda ip, protocol_id, values: made.append((ip, protocol_id, values)) or "run-1"
    try:
        page = _Page(visible={"Apply offsets", "Proceed to run"}, route=f"#/protocols/{pid}")
        plain = launch_mod.Launch(page, "P", "1/1/26", setup_steps=["CSV File"])
        assert [label for label, _ in plain.steps()][1:4] == ["Start setup", "CSV File", "Confirm values"]
        launch = launch_mod.Launch(page, "P", "1/1/26", setup_steps=["CSV File"], rtp={"dot_bottom": 0.3})
        labels = [label for label, _ in launch.steps()]
        assert labels[1] == launch_mod.CREATE_RUN and not {"Start setup", "CSV File", "Confirm values"} & set(labels)
        asyncio.run(launch.run())
        assert made == [("10.0.0.5", pid, {"dot_bottom": 0.3})] and routes == ["#/runs/run-1/setup"]
        assert taps == ["row", "^Labware offsets$", "Apply offsets", "play", "Start run", "Proceed to run"], taps
    finally:
        launch_mod.tap, launch_mod.protocol_row, launch_mod.create_run, launch_mod.goto_route = real


def test_automation_values_win_over_the_drivers_own():
    real = launch_mod.RTP
    launch_mod.RTP = {"P": {"n": 48}}
    try:
        assert launch_mod.Launch(None, "P", "1/1/26", rtp={"n": 96, "camera": True}).rtp == {"n": 48, "camera": True}
    finally:
        launch_mod.RTP = real


def test_offsets_already_applied_goes_back_to_the_setup_list():
    """10.2 applies offsets itself: the screen says Offsets applied and has no Apply offsets."""
    taps = []

    async def protocol_row(*_args, **_kwargs):
        return "row"

    real = launch_mod.tap, launch_mod.protocol_row
    launch_mod.tap, launch_mod.protocol_row = _named_taps(taps), protocol_row
    try:
        launch = launch_mod.Launch(_Page(visible={"Offsets applied"}), "P", "1/1/26", confirm_values=False, proceed_to_run=False)
        asyncio.run(launch.run())
    finally:
        launch_mod.tap, launch_mod.protocol_row = real
    assert taps == ["row", "Start setup", "^Labware offsets$", "button", "play", "Start run"], taps


def test_start_run_straight_to_the_run_screen_needs_no_proceed_to_run():
    taps = []
    real = launch_mod.tap
    launch_mod.tap = _named_taps(taps)
    try:
        asyncio.run(launch_mod.Launch(_Page(visible={"pause"}), "P", "1/1/26")._proceed_to_run())
        asyncio.run(launch_mod.Launch(_Page(visible={"Proceed to run"}), "P", "1/1/26")._proceed_to_run())
    finally:
        launch_mod.tap = real
    assert taps == ["Proceed to run"], taps


def test_confirm_placements_taps_labware_and_liquids_then_confirm():
    launch = launch_mod.Launch(_Page(), "P", "1/1/26", apply_offsets=False, confirm_placements=True)
    labels = [label for label, _ in launch.steps()]
    assert labels[2:5] == ["Confirm values", "Labware & liquids", "Confirm placements"], labels


def test_create_run_keeps_the_csv_the_protocol_last_used():
    posted = []

    class Requests:
        def get(self, url, **_kwargs):
            if url.endswith("/protocols/p1"):
                return _Response({"data": {"analysisSummaries": [{"id": "a0"}, {"id": "a1"}]}})
            assert url.endswith("/analyses/a1"), url
            params = [{"variableName": "csv", "type": "csv_file", "file": {"id": "f1"}}, {"variableName": "n", "type": "int"}]
            return _Response({"data": {"runTimeParameters": params}})

        def post(self, url, json, **_kwargs):
            posted.append((url, json))
            return _Response({"data": {"id": "r1"}}, 201)

    real, launch_mod.requests = launch_mod.requests, Requests()
    try:
        assert launch_mod.create_run("10.0.0.5", "p1", {"n": 8}) == "r1"
    finally:
        launch_mod.requests = real
    assert posted == [(
        "http://10.0.0.5:31950/runs",
        {"data": {"protocolId": "p1", "runTimeParameterValues": {"n": 8}, "runTimeParameterFiles": {"csv": "f1"}}},
    )]


def test_update_robot_sends_the_release_and_waits_for_it():
    import requests

    from utils import update as update_mod

    calls, versions = [], ["10.0.0", "10.0.0", "10.1.0"]

    class Requests:
        RequestException = requests.RequestException

        def get(self, url, **_kwargs):
            calls.append(("get", url.split(":31950")[-1]))
            if url.endswith("/health"):
                return _Response({"api_version": versions.pop(0) if len(versions) > 1 else versions[0]})
            return _Response({"stage": "writing"})

        def post(self, url, **kwargs):
            path = url.split(":31950")[-1]
            calls.append(("post", path))
            if path == "/server/update/begin" and calls.count(("post", path)) == 1:
                return _Response({"error": "session-already-active"}, 409)
            if path.endswith("/file"):
                assert "system-update.zip" in kwargs["files"]
            return _Response({"token": "t1"}, 201)

    with tempfile.NamedTemporaryFile(suffix=".zip") as zipfile:
        real = update_mod.requests, update_mod.system_zip, update_mod.POLL_S
        update_mod.requests, update_mod.POLL_S = Requests(), 0
        update_mod.system_zip = lambda tag: Path(zipfile.name)
        try:
            assert update_mod.update_robot("10.0.0.5", "v10.1.0") is True
            assert [c for c in calls if c[0] == "post"] == [
                ("post", "/server/update/begin"),
                ("post", "/server/update/cancel"),
                ("post", "/server/update/begin"),
                ("post", "/server/update/t1/file"),
            ], calls
            calls.clear()
            versions[:] = ["10.2.0-alpha.5"]
            assert update_mod.update_robot("10.0.0.5", "v10.1.1") is False, "never downgrades"
            assert calls == [("get", "/health")]
        finally:
            update_mod.requests, update_mod.system_zip, update_mod.POLL_S = real


def test_release_updates_the_robot_before_the_loop():
    updated = []
    real = soak.update_robot
    soak.update_robot = lambda ip, tag: updated.append((ip, tag))
    os.environ["ABR_RELEASE"] = "v10.1.0"
    try:
        mod, events = _drive("abr5", outcomes=["completed"])
    finally:
        soak.update_robot = real
        del os.environ["ABR_RELEASE"]
    assert updated == [(mod.ROBOT_IP, "v10.1.0")] and events[0][0] == "connect"


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok", len(DRIVERS), "drivers")


if __name__ == "__main__":
    main()
