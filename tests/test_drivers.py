"""python tests/test_drivers.py"""

import asyncio
import builtins
import importlib
import sys
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DRIVERS = sorted(p.stem for p in (ROOT / "protocol_runs").glob("*.py") if p.stem != "__init__")
OUTCOMES = ["completed", "error", "error", "completed", "completed", "error"]


class _Done(Exception):
    pass


def _drive(name, hours=None, clock=None):
    mod = importlib.import_module(f"protocol_runs.{name}")
    events = []

    @asynccontextmanager
    async def connect(ip):
        events.append(("connect", ip))
        yield object()

    class Launch:
        def __init__(self, page, protocol_name, *_args, **_kwargs):
            self.protocol_name = protocol_name

        async def run(self):
            if sum(e[0] == "launch" for e in events) == len(OUTCOMES):
                raise _Done
            events.append(("launch", self.protocol_name))
            if clock is not None:
                clock[0] += 5 * 3600

    async def wait_for_run_outcome(page, *args, **kwargs):
        assert not args and not kwargs, f"{name} passes a timeout to wait_for_run_outcome"
        outcome = OUTCOMES[sum(e[0] == "outcome" for e in events)]
        events.append(("outcome", outcome))
        return outcome

    async def reset(page):
        events.append(("reset",))

    async def file_jira(ip):
        events.append(("jira", ip))

    def start_summary_agent(ip, protocol_name=None):
        events.append(("summary", protocol_name))

    def no_input(*_args):
        raise AssertionError(f"{name} asks for input")

    mod.connect, mod.Launch, mod.wait_for_run_outcome, mod.reset = connect, Launch, wait_for_run_outcome, reset
    mod.agent_runner.file_jira = file_jira
    mod.agent_runner.start_summary_agent = start_summary_agent
    real_input, builtins.input = builtins.input, no_input
    try:
        asyncio.run(mod.run(hours))
    except _Done:
        pass
    finally:
        builtins.input = real_input
    return mod, events


def test_every_driver_runs_the_same_loop():
    for name in DRIVERS:
        mod, events = _drive(name)
        ip = mod.ROBOT_IP
        expected = [("connect", ip)]
        for i, outcome in enumerate(OUTCOMES):
            protocol = mod.START_PROTOCOL if i % 2 == 0 else mod.REVERSE_PROTOCOL
            expected.append(("launch", protocol))
            expected.append(("outcome", outcome))
            expected.append(("jira", ip) if outcome == "error" else ("summary", protocol))
            expected.append(("reset",))
        assert events == expected, f"{name}:\n{events}\n!=\n{expected}"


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


def main():
    test_every_driver_runs_the_same_loop()
    test_twelve_hour_shift_stops_before_a_protocol_that_would_overrun()
    test_shift_without_history_runs_while_time_is_left()
    print("ok", len(DRIVERS), "drivers")


if __name__ == "__main__":
    main()
