"""python tests/test_custom_drivers.py"""

import asyncio
import json
import os
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["ABR_STATE_DIR"] = tempfile.mkdtemp()

import abr_runner
from abr_orchestrator import fleet
from abr_runner import automations, custom_drivers, runner
from utils import custom_driver, soak
from utils import launch as launch_mod

IP = "10.14.19.114"
LEG = {"protocol": "Olink Target 96/ 48 v3 Deck Safe", "date_added": "9/17/26"}
REVERSE = {"protocol": "Reverse Olink Target 96/48 v3 Deck", "date_added": "8/25/26"}


def _raises(fn, error=ValueError) -> str:
    try:
        fn()
    except error as exc:
        return str(exc)
    raise AssertionError(f"{fn} did not raise {error.__name__}")


def _body(**extra):
    return {"name": "Olink camera soak", "robot": "abr6", "kind": "spec", "spec": {"legs": [LEG, REVERSE]}, **extra}


def test_clean_spec_fills_launch_defaults():
    spec = custom_drivers.clean_spec({"legs": [LEG, REVERSE]})
    assert spec["loop"] == "forward_reverse" and spec["agents"] == {"summary_agent": True, "jira_agent": True}
    assert spec["legs"][0] == {
        **LEG, "rtp": {}, "confirm_values": True, "apply_offsets": True, "proceed_to_run": True,
        "confirm_placements": False, "camera": None, "setup_steps": [],
    }
    leg = {
        **LEG, "rtp": {"enable_camera": True, "error_capture_duration": 60}, "proceed_to_run": False,
        "camera": {"enabled": True, "live_video": False},
        "setup_steps": [{"text": "CSV File"}, {"role": "button", "name": "Back to previous page"}],
    }
    once = custom_drivers.clean_spec({"loop": "once", "legs": [leg], "agents": {"summary_agent": False}})
    assert once["legs"][0]["camera"] == {"enabled": True, "live_video": False}
    assert once["agents"] == {"summary_agent": False, "jira_agent": True}
    for bad, says in (
        ({"legs": [LEG]}, "takes 2"),
        ({"loop": "single_repeat", "legs": [LEG, REVERSE]}, "takes 1"),
        ({"loop": "twice", "legs": [LEG]}, "loop must be"),
        ({"legs": [{**LEG, "date_added": "2026-09-17"}, REVERSE]}, "Date Added"),
        ({"legs": [{**LEG, "protocol": " "}, REVERSE]}, "protocol name"),
        ({"legs": [{**LEG, "rtp": {"n": [1]}}, REVERSE]}, "rtp"),
        ({"legs": [{**LEG, "camera": {"zoom": True}}, REVERSE]}, "camera"),
        ({"legs": [{**LEG, "camera": {"enabled": "yes"}}, REVERSE]}, "camera"),
        ({"legs": [{**LEG, "setup_steps": [{"role": "script", "name": "x"}]}, REVERSE]}, "setup step"),
        ({"legs": [{**LEG, "setup_steps": ["CSV File"]}, REVERSE]}, "setup step"),
    ):
        assert says in _raises(lambda: custom_drivers.clean_spec(bad)), bad


def test_check_code():
    good = f'ROBOT_IP = "{IP}"\n\ndef launches(page):\n    return ()\n'
    assert custom_drivers.check_code(good, IP) == good
    assert "ROBOT_IP" in _raises(lambda: custom_drivers.check_code(good, "10.0.0.1"))
    assert "launches" in _raises(lambda: custom_drivers.check_code(f'ROBOT_IP = "{IP}"\n', IP))
    assert "line 1" in _raises(lambda: custom_drivers.check_code("def (:\n", IP))


def test_save_registers_edit_delete(tmp: Path):
    abr_runner.init(tmp)
    assert "unknown robot" in _raises(lambda: custom_drivers.save_driver(tmp, _body(), robot_ip=None, by="me", owner="me"))
    saved = custom_drivers.save_driver(tmp, _body(prompt="soak olink with camera"), robot_ip=IP, by="me", owner="me")
    driver_id, script_id = saved["driver_id"], saved["script_id"]
    assert script_id == "custom-" + driver_id and saved["prompt"] == "soak olink with camera"
    assert custom_drivers.list_drivers(tmp, owner="you") == []
    (script,) = [s for s in runner.list_scripts(tmp) if s["script_id"] == script_id]
    assert json.loads(script["command"]) == ["{python}", "main.py", script_id] and script["enabled"]
    assert json.loads(script["tags"]) == [f"ip:{IP}", "custom"] and script["display_name"] == "Olink camera soak"
    assert custom_drivers.registered(tmp) == [script_id]
    (abr6,) = [row for row in fleet.snapshot(tmp) if row["ip"] == IP]
    assert script_id in abr6["drivers"] and abr6["driver_names"] == {script_id: "Olink camera soak"}, abr6

    edited = custom_drivers.save_driver(
        tmp, _body(name="Olink once", spec={"loop": "once", "legs": [LEG]}), driver_id, robot_ip=IP, by="me", owner="me"
    )
    assert custom_drivers.load(tmp, script_id)["spec"]["loop"] == "once", "the next start runs the edit"
    assert [s["display_name"] for s in runner.list_scripts(tmp) if s["script_id"] == script_id] == ["Olink once"]
    _raises(lambda: custom_drivers.save_driver(tmp, _body(), driver_id, robot_ip=IP, by="you", owner="you"), LookupError)

    run_id = runner.enqueue(tmp, script_id, {"mode": "24/7"})
    assert "stop it before moving" in _raises(
        lambda: custom_drivers.save_driver(tmp, _body(robot="abr5"), driver_id, robot_ip="10.14.19.67", by="me", owner="me")
    )
    assert "stop its driver" in _raises(lambda: custom_drivers.delete_driver(tmp, driver_id, owner="me"))
    runner.request_cancel(tmp, run_id)
    custom_drivers.delete_driver(tmp, driver_id, owner="me")
    assert custom_drivers.list_drivers(tmp, owner="me") == [] and custom_drivers.registered(tmp) == []
    assert "deleted" in _raises(lambda: custom_drivers.load(tmp, script_id), LookupError)
    assert "unknown script" in _raises(lambda: runner.enqueue(tmp, script_id, {}))


def test_code_driver_is_checked_and_loaded(tmp: Path):
    abr_runner.init(tmp)
    bad = _body(kind="code", code='ROBOT_IP = "10.0.0.1"\ndef launches(page):\n    return ()\n')
    assert "ROBOT_IP" in _raises(lambda: custom_drivers.save_driver(tmp, bad, robot_ip=IP, by="me", owner="me"))
    code = f'ROBOT_IP = "{IP}"\nNAME = "from code"\n\ndef launches(page):\n    return ("forward", "reverse")\n'
    script_id = custom_drivers.save_driver(tmp, _body(kind="code", code=code), robot_ip=IP, by="me", owner="me")["script_id"]
    real = custom_driver._state
    custom_driver._state = lambda: tmp
    try:
        module = custom_driver.load(script_id)
    finally:
        custom_driver._state = real
    assert module.NAME == "from code" and module.launches(None) == ("forward", "reverse") and callable(module.run)
    assert (tmp / "custom-drivers" / f"{script_id}.py").read_text() == code


def test_spec_driver_builds_launches():
    spec = {
        "loop": "forward_reverse",
        "legs": [
            {
                **LEG, "rtp": {"enable_camera": True}, "proceed_to_run": False, "confirm_placements": True,
                "camera": {"enabled": True}, "setup_steps": [{"text": "CSV File"}, {"role": "button", "name": "Back"}],
            },
            {**REVERSE, "apply_offsets": False},
        ],
    }

    class Page:
        def get_by_role(self, role, name=None):
            return type("L", (), {"first": f"{role}:{name}"})()

    forward, reverse = custom_driver.SpecDriver(IP, spec).launches(Page())
    assert forward.protocol_name == LEG["protocol"] and forward.date_added == "9/17/26"
    assert forward.rtp == {"enable_camera": True} and forward.camera == {"enabled": True}
    assert (forward.proceed_to_run, forward.confirm_placements, forward.apply_offsets) == (False, True, True)
    assert forward.setup_steps[0] == "CSV File" and forward.setup_steps[1]() == "button:Back"
    assert reverse.apply_offsets is False and reverse.rtp == {} and reverse.camera is None


def _soak(loop, legs, outcomes, *, summary=True, jira=True):
    """Run soak with fake screens. Returns the events; stops when outcomes run out."""
    events = []

    class Done(Exception):
        pass

    class Launch:
        def __init__(self, name):
            self.protocol_name, self.step = name, None

        async def run(self):
            events.append(("launch", self.protocol_name))

    @asynccontextmanager
    async def connect(ip, reset_first=True):
        yield object()

    async def outcome(page):
        if not outcomes:
            raise Done
        return outcomes.pop(0)

    async def reset(page):
        events.append(("reset",))

    async def file_jira(ip):
        events.append(("jira",))

    async def on_run_screen(page):
        return True

    saved = (soak.connect, soak.wait_for_run_outcome, soak.reset, soak.on_run_screen, soak.record_outcome,
             soak.agent_runner.file_jira, soak.agent_runner.start_summary_agent)
    soak.connect, soak.wait_for_run_outcome, soak.reset, soak.on_run_screen = connect, outcome, reset, on_run_screen
    soak.record_outcome = lambda *_args: None
    soak.agent_runner.file_jira = file_jira
    soak.agent_runner.start_summary_agent = lambda ip, name=None: events.append(("summary", name))
    try:
        asyncio.run(soak.soak(IP, lambda page: tuple(Launch(name) for name in legs), loop=loop, summary=summary, jira=jira))
        events.append(("returned",))
    except Done:
        pass
    finally:
        (soak.connect, soak.wait_for_run_outcome, soak.reset, soak.on_run_screen, soak.record_outcome,
         soak.agent_runner.file_jira, soak.agent_runner.start_summary_agent) = saved
    return events


def test_loop_modes():
    from utils import checkpoint

    checkpoint.checkpoint_path(IP).unlink(missing_ok=True)
    once = _soak("once", ["F", "R"], ["completed", "error", "completed"])
    assert once == [
        ("launch", "F"), ("summary", "F"), ("reset",), ("launch", "R"), ("jira",), ("reset",), ("returned",)
    ], once
    repeat = _soak("single_repeat", ["F"], ["completed", "completed"])
    assert repeat == [("launch", "F"), ("summary", "F"), ("reset",), ("launch", "F"), ("summary", "F"), ("reset",), ("launch", "F")], repeat
    quiet = _soak("once", ["F"], ["error"], jira=False)
    assert quiet == [("launch", "F"), ("reset",), ("returned",)], quiet
    assert "loop must be" in _raises(lambda: asyncio.run(soak.soak(IP, None, loop="twice")))


class _CameraScreen:
    """The run-setup list, then the Camera screen once its row is tapped. Rows flip when tapped."""

    DESCRIPTIONS = {"Live video": "View real-time video", "Error image capture": "Capture an image on error"}

    def __init__(self, state, stuck=(), confirm=True):
        self.state, self.stuck, self.on_camera, self.taps = dict(state), set(stuck), False, []
        self.confirm = confirm

    def text(self, label):
        if self.on_camera and label == "Camera":
            return ["Camera\nConfirm preferences", f"Camera\n{'Enabled' if self.state['Camera'] else 'Disabled'}"]
        if self.on_camera and label in self.state:
            return [f"{label}\n{self.DESCRIPTIONS[label]}\n{'On' if self.state[label] else 'Off'}"]
        return [label] if label == "Camera" else []


class _Box:
    def __init__(self, screen, label, i, depth=0):
        self.screen, self.label, self.i, self.depth = screen, label, i, depth
        self.name = label

    @property
    def first(self):
        return self

    def nth(self, i):
        return _Box(self.screen, self.label, i)

    def locator(self, xpath):
        return _Box(self.screen, self.label, self.i, int(xpath.rsplit("[", 1)[1].rstrip("]")))

    async def count(self):
        return len(self.screen.text(self.label))

    async def inner_text(self):
        full = self.screen.text(self.label)[self.i]
        return full if self.depth >= 2 else full.split("\n")[0]

    async def wait_for(self, **_kwargs):
        pass

    def or_(self, _other):
        return self

    async def is_visible(self):
        return self.label != "Confirm preferences" or self.screen.confirm


class _CameraPage:
    def __init__(self, screen):
        self.screen = screen

    def get_by_text(self, label, exact=True):
        return _Box(self.screen, label, 0)

    def get_by_role(self, role, name=None):
        return _Box(self.screen, name, 0)


def _camera(state, want, stuck=(), confirm=True):
    screen = _CameraScreen(state, stuck, confirm)

    async def tap(page, target, timeout):
        screen.taps.append(target.name)
        if target.name == "Camera" and not screen.on_camera:
            screen.on_camera = True
        elif target.name == "Confirm preferences":
            screen.confirm = False
        elif target.name is None:
            screen.on_camera = False
        elif target.name not in screen.stuck:
            screen.state[target.name] = not screen.state[target.name]

    real = launch_mod.tap
    launch_mod.tap = tap
    try:
        asyncio.run(launch_mod.Launch(_CameraPage(screen), "P", "1/1/26", camera=want)._camera())
    finally:
        launch_mod.tap = real
    return screen


def test_camera_sets_only_what_differs_then_confirms():
    start = {"Camera": True, "Live video": False, "Error image capture": True}
    screen = _camera(start, {"enabled": True, "live_video": True, "error_image_capture": True})
    assert screen.taps == ["Camera", "Live video", "Confirm preferences", None], "confirm stays on Camera; back"
    assert screen.state == {**start, "Live video": True} and not screen.on_camera
    off = _camera(start, {"enabled": False, "live_video": True})
    assert off.taps == ["Camera", "Camera", "Confirm preferences", None], "camera off leaves the other rows alone"
    said = _raises(lambda: _camera(start, {"live_video": True}, stuck={"Live video"}), launch_mod.StepError)
    assert "Live video stayed Off" in said
    back = _camera(start, {"live_video": False}, confirm=False)
    assert back.taps == ["Camera", None] and not back.on_camera, "no Confirm preferences: back to the setup list"


def test_camera_step_is_skipped_without_a_camera_row():
    class Page(_CameraPage):
        def get_by_text(self, label, exact=True):
            return _Box(_CameraScreen({}), "none", 0)

    taps = []

    async def tap(page, target, timeout):
        taps.append(target)

    real = launch_mod.tap
    launch_mod.tap = tap
    try:
        asyncio.run(launch_mod.Launch(Page(None), "P", "1/1/26", camera={"enabled": True})._camera())
    finally:
        launch_mod.tap = real
    assert taps == []


def test_automations_take_custom_drivers_and_see_the_robot_busy(tmp: Path):
    abr_runner.init(tmp)
    script_id = custom_drivers.save_driver(tmp, _body(), robot_ip=IP, by="me", owner="me")["script_id"]
    auto = automations.save_automation(tmp, {"name": "Custom", "robots": [script_id, "abr5"]}, by="me", owner="me")
    runner.enqueue(tmp, "abr6", {"mode": "24/7"})
    started = automations.fire(tmp, auto)
    assert started[script_id] is None, "abr6 already has a driver queued on the same robot"
    assert started["abr5"] is not None


def test_brief_is_one_luna_call_on_the_configured_host():
    import agents

    from abr_orchestrator import driver_brief
    from agent import agent_model

    seen = {}

    async def fake_run(agent, prompt, max_turns):
        seen.update(agent=agent, prompt=prompt, max_turns=max_turns)
        leg = driver_brief.BriefLeg(
            protocol="Olink", date_added="9/17/26", parameter_requests=["48 samples"], confirm_values=True,
            apply_offsets=True, confirm_placements=False, proceed_to_run=True, camera=driver_brief.Camera(enabled="on"),
            setup_steps=[],
        )
        brief = driver_brief.Brief(
            name="ABR6 Olink", goal="Soak Olink.", loop="single_repeat", legs=[leg], summary_agent=True,
            jira_agent=False, custom_behavior=[], open_questions=[],
        )
        return type("Result", (), {"final_output": brief})()

    real_run, real_model = agents.Runner.run, agent_model.get()
    agents.Runner.run = fake_run
    agent_model.use("us.openai.gpt-6.1-terra")
    try:
        protocols = [{"name": "Olink", "date_added": "9/17/26"}, {"name": "camera", "date_added": "9/11/26"}]
        out = asyncio.run(driver_brief.write("abr6", protocols, "run olink with 48 samples, camera on " + "x" * 5000))
    finally:
        agents.Runner.run, _ = real_run, agent_model.use(real_model)
    assert seen["agent"].model == "us.openai.gpt-6-luna" and seen["agent"].output_type is driver_brief.Brief
    assert seen["max_turns"] == 1 and seen["agent"].tools == []
    assert "- Olink | 9/17/26\n- camera | 9/11/26" in seen["prompt"] and "<request>\nrun olink" in seen["prompt"]
    assert len(seen["prompt"]) < 4200, "the request is capped"
    assert out["legs"][0]["camera"] == {"enabled": "on", "live_video": "leave", "error_image_capture": "leave"}


def test_brief_falls_back_to_terra_when_luna_is_down():
    import agents
    import httpx2
    from openai import InternalServerError

    from abr_orchestrator import driver_brief
    from agent import agent_model

    models = []

    async def fake_run(agent, prompt, max_turns):
        models.append(agent.model)
        if "luna" in agent.model:
            raise InternalServerError("down", response=httpx2.Response(503, request=httpx2.Request("POST", "http://x")), body=None)
        brief = driver_brief.Brief(
            name="ABR6 Olink", goal="Soak.", loop="once", legs=[], summary_agent=True, jira_agent=True,
            custom_behavior=[], open_questions=[],
        )
        return type("Result", (), {"final_output": brief})()

    real_run, real_model = agents.Runner.run, agent_model.get()
    agents.Runner.run = fake_run
    agent_model.use("us.openai.gpt-6.1-terra")
    try:
        out = asyncio.run(driver_brief.write("abr6", [], "soak olink"))
    finally:
        agents.Runner.run, _ = real_run, agent_model.use(real_model)
    assert models == ["us.openai.gpt-6-luna", "us.openai.gpt-6.1-terra"] and out["name"] == "ABR6 Olink"


def test_build_reads_spec_or_allowed_code(tmp: Path):
    from abr_orchestrator import driver_builds

    assert "write custom_driver.json" in _raises(lambda: driver_builds.read(tmp, IP, allow_code=True))
    (tmp / "custom_driver.py").write_text(f'ROBOT_IP = "{IP}"\ndef launches(page):\n    return ()\n')
    assert "may not save Python" in _raises(lambda: driver_builds.read(tmp, IP, allow_code=False))
    assert driver_builds.read(tmp, IP, allow_code=True)["kind"] == "code"
    (tmp / "custom_driver.json").write_text("{")
    assert "not both" in _raises(lambda: driver_builds.read(tmp, IP, allow_code=True))
    (tmp / "custom_driver.py").unlink()
    assert "line 1" in _raises(lambda: driver_builds.read(tmp, IP, allow_code=True))


class _Robot:
    """The robot's /runs as httpx sees it."""

    def __init__(self, runs):
        self.runs, self.patched = runs, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, **_):
        assert "/runs?" in url, url
        data = {"data": list(self.runs)}
        return type("R", (), {"raise_for_status": lambda r: None, "json": lambda r: data})()

    async def patch(self, url, json, **_):
        self.patched.append((url.rsplit("/", 1)[1], json))


def test_build_saves_the_agents_driver_and_tidies_the_screen(tmp: Path):
    import httpx2

    from abr_orchestrator import driver_brief, driver_builds, robots_api
    from agent import agent_runner

    abr_runner.init(tmp)
    robot = _Robot([{"id": "theirs", "current": False, "status": "succeeded", "createdAt": "2026-01-01T00:00:00Z"}])
    brief = {"name": "Olink camera soak", "legs": [], "custom_behavior": []}
    calls = []

    async def agent(ip, root, prompt, *, odd, allow_code, check, trigger):
        calls.append({"odd": odd, "prompt": prompt})
        assert "write custom_driver.json" in _raises(check)
        assert (root / "utils" / "launch.py").is_file() and not (root / "tests").exists()
        (root / "custom_driver.json").write_text(json.dumps({"legs": [LEG, REVERSE]}))
        check()
        if odd:
            robot.runs.append({"id": "mine", "current": True, "status": "idle", "createdAt": "2099-01-01T00:00:00+00:00"})
        return "Built it."

    async def protocols(ip, client):
        return [{"name": LEG["protocol"], "date_added": LEG["date_added"]}]

    async def write(robot_name, found, text):
        return brief

    dashboards = []

    async def dashboard(ip, trigger):
        dashboards.append(ip)

    patches = [
        (httpx2, "AsyncClient", lambda: robot), (runner, "_state", lambda: tmp), (driver_builds, "WORKSPACES", tmp / "ws"),
        (robots_api, "protocol_list", protocols), (driver_brief, "write", write),
        (agent_runner, "custom_driver_agent", agent), (agent_runner, "_on_dashboard", lambda ip: False),
        (agent_runner, "dashboard_agent", dashboard),
    ]
    real = [(obj, name, getattr(obj, name)) for obj, name, _ in patches]
    for obj, name, value in patches:
        setattr(obj, name, value)
    try:
        go = lambda: asyncio.run(driver_builds.build("abr6", IP, "soak olink", owner="me", by="me", allow_code=False))
        out = go()
        assert calls[0]["odd"] and "Touchscreen: attached" in calls[0]["prompt"] and "soak olink" in calls[0]["prompt"]
        assert out["touchscreen"] == "used" and out["closed_runs"] == ["mine"] and dashboards == [IP]
        assert robot.patched == [("mine", {"data": {"current": False}})], "only the run it opened is closed"
        driver = out["driver"]
        assert driver["kind"] == "spec" and driver["brief"] == brief and driver["prompt"] == "soak olink"
        assert custom_drivers.load(tmp, driver["script_id"])["spec"]["legs"][0]["protocol"] == LEG["protocol"]
        assert list((tmp / "ws").iterdir()) == [], "the workspace is removed"

        runner.enqueue(tmp, "abr6", {"mode": "24/7"})
        out = go()
        assert not calls[1]["odd"] and "driver abr6 is queued" in calls[1]["prompt"] and out["closed_runs"] == []
        assert out["driver"]["driver_id"] != driver["driver_id"] and len(dashboards) == 1
    finally:
        for obj, name, value in real:
            setattr(obj, name, value)


def main():
    for fn in (test_clean_spec_fills_launch_defaults, test_check_code, test_spec_driver_builds_launches, test_loop_modes,
               test_camera_sets_only_what_differs_then_confirms, test_camera_step_is_skipped_without_a_camera_row,
               test_brief_is_one_luna_call_on_the_configured_host, test_brief_falls_back_to_terra_when_luna_is_down):
        fn()
        print(fn.__name__)
    with tempfile.TemporaryDirectory() as raw:
        for fn in (test_save_registers_edit_delete, test_code_driver_is_checked_and_loaded,
                   test_automations_take_custom_drivers_and_see_the_robot_busy, test_build_reads_spec_or_allowed_code,
                   test_build_saves_the_agents_driver_and_tidies_the_screen):
            path = Path(raw) / fn.__name__
            path.mkdir()
            fn(path)
            print(fn.__name__)
    print("ok")


if __name__ == "__main__":
    main()
