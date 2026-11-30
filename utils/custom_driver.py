"""A custom driver as a module like protocol_runs/abr6.py: ROBOT_IP, launches(page), run().

`python main.py custom-<id>` loads the approved version from the registry
(abr_runner.custom_drivers). A spec driver builds its Launch list from the spec; a code driver is
the approved Python, written to <state>/custom-drivers/<script id>.py and imported from there.
"""

import importlib.util

from abr_runner import custom_drivers
from abr_runner.runner import _state
from utils.launch import Launch
from utils.soak import soak


def _setup_step(page, step):
    if "text" in step:
        return step["text"]
    return lambda: page.get_by_role(step["role"], name=step["name"]).first


def launch_of(page, leg: dict) -> Launch:
    return Launch(
        page,
        leg["protocol"],
        leg["date_added"],
        confirm_values=leg["confirm_values"],
        apply_offsets=leg["apply_offsets"],
        proceed_to_run=leg["proceed_to_run"],
        confirm_placements=leg["confirm_placements"],
        camera=leg["camera"],
        setup_steps=[_setup_step(page, step) for step in leg["setup_steps"]],
        rtp=leg["rtp"],
    )


class SpecDriver:
    def __init__(self, robot_ip: str, spec: dict):
        self.ROBOT_IP = robot_ip
        self.spec = custom_drivers.clean_spec(spec)

    def launches(self, page):
        return tuple(launch_of(page, leg) for leg in self.spec["legs"])

    async def run(self, hours=None, start=None):
        agents = self.spec["agents"]
        await soak(
            self.ROBOT_IP, self.launches, hours, start,
            loop=self.spec["loop"], summary=agents["summary_agent"], jira=agents["jira_agent"],
        )


def _code_module(script_id: str, code: str):
    path = _state() / "custom-drivers" / f"{script_id}.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(code)
    spec = importlib.util.spec_from_file_location(f"custom_drivers.{script_id.replace('-', '_')}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "run"):
        async def run(hours=None, start=None):
            await soak(module.ROBOT_IP, module.launches, hours, start)

        module.run = run
    return module


def load(script_id: str):
    driver = custom_drivers.load_live(_state(), script_id)
    if driver["kind"] == "spec":
        return SpecDriver(driver["robot_ip"], driver["live_spec"])
    return _code_module(script_id, driver["live_code"])
