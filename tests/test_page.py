"""python tests/test_page.py"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils import page as page_mod

page_mod.RETRY_S = 0
page_mod.STABLE_S = 0


class _Browser:
    def __init__(self, screen):
        self.screen = screen

    async def close(self):
        self.screen.closed += 1


class _Inner:
    def __init__(self, screen):
        self.context = type("C", (), {"browser": _Browser(screen)})()


class _Hash:
    def __init__(self, route):
        self.route = route
        self.waits = 0
        self.after_read = []  # routes the app moves to after each hash read

    async def evaluate(self, script, *args):
        del script
        if args:
            self.route = args[0]
            return self.route
        route = self.route
        if self.after_read:
            self.route = self.after_read.pop(0)
        return route

    async def wait_for_function(self, script, timeout=0):
        del script, timeout
        self.waits += 1
        if not page_mod.is_dashboard(self.route):
            raise TimeoutError("still on " + self.route)


class Screen:
    def __init__(self, route, open_failures=0):
        self.robot_ip = "10.14.19.116"
        self.hash = _Hash(route)
        self._page = _Inner(self)
        self.closed = 0
        self.opens = 0
        self.open_failures = open_failures

    def __getattr__(self, name):
        return getattr(self.hash, name)

    async def open(self):
        self.opens += 1
        if self.open_failures:
            self.open_failures -= 1
            raise ConnectionError("robot unreachable")
        self._page = _Inner(self)


def _agent(screen, outcomes):
    """A dashboard agent whose nth run does outcomes[n]: 'home', 'quit', or an exception."""
    seen = []

    async def agent(ip, **_kwargs):
        assert screen._page is None, "driver still attached while the agent runs"
        outcome = outcomes[len(seen)]
        seen.append(ip)
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome == "home":
            screen.hash.route = "#/dashboard"

    page_mod.agent_runner.dashboard_agent = agent
    return seen


def test_hash():
    assert page_mod.is_dashboard("#/dashboard")
    assert not page_mod.is_dashboard("#/protocols")
    assert not page_mod.is_dashboard("#/runs/abc")


def test_already_home():
    screen = Screen("#/dashboard")
    _agent(screen, [])
    asyncio.run(page_mod.ensure_dashboard(screen))
    assert screen.opens == 0
    assert not screen.closed


def test_sends_agent():
    screen = Screen("#/protocols")
    seen = _agent(screen, ["home"])
    asyncio.run(page_mod.ensure_dashboard(screen))
    assert seen == ["10.14.19.116"]
    assert screen.closed == 1
    assert screen.opens == 1
    assert screen.hash.waits == 1


def test_respawns_until_home():
    screen = Screen("#/runs/abc/summary")
    seen = _agent(screen, ["quit", "quit", "home"])
    asyncio.run(page_mod.ensure_dashboard(screen))
    assert len(seen) == 3
    assert screen.hash.route == "#/dashboard"
    assert screen._page is not None


def test_agent_errors_do_not_stop_the_driver():
    from agents.exceptions import MaxTurnsExceeded

    screen = Screen("#/runs/abc/summary")
    seen = _agent(screen, [MaxTurnsExceeded("Max turns (30) exceeded"), RuntimeError("gateway 502"), "home"])
    asyncio.run(page_mod.ensure_dashboard(screen))
    assert len(seen) == 3
    assert screen.hash.route == "#/dashboard"


def test_gives_up_for_a_person_after_the_cap():
    screen = Screen("#/runs/abc/summary")
    seen = _agent(screen, ["quit"] * page_mod.MAX_DASHBOARD_AGENTS)
    try:
        asyncio.run(page_mod.ensure_dashboard(screen))
    except page_mod.DashboardError as exc:
        assert "needs a person" in str(exc)
    else:
        raise AssertionError("ensure_dashboard kept going past the cap")
    assert len(seen) == page_mod.MAX_DASHBOARD_AGENTS


def test_reconnects_when_robot_is_unreachable():
    screen = Screen("#/runs/abc/summary", open_failures=2)
    seen = _agent(screen, ["home"])
    asyncio.run(page_mod.ensure_dashboard(screen))
    assert seen == ["10.14.19.116"]
    assert screen.opens == 3
    assert screen.hash.route == "#/dashboard"


def test_ctrl_c_still_stops_the_driver():
    screen = Screen("#/runs/abc/summary")
    _agent(screen, [KeyboardInterrupt()])
    try:
        asyncio.run(page_mod.ensure_dashboard(screen))
    except KeyboardInterrupt:
        pass
    else:
        raise AssertionError("KeyboardInterrupt was swallowed")


def test_reset_spawns_agent():
    screen = Screen("#/runs/abc/summary")
    seen = _agent(screen, ["quit", "home"])

    async def wait_for_timeout(_ms):
        return None

    class _Text:
        async def wait_for(self, **_kwargs):
            return None

    screen.hash.wait_for_timeout = wait_for_timeout
    screen.hash.get_by_text = lambda *_args, **_kwargs: _Text()
    asyncio.run(page_mod.reset(screen))
    assert len(seen) == 2
    assert screen.hash.route == "#/protocols"


def test_transient_dashboard_is_not_home():
    # The app shows #/dashboard, then redirects back to the summary of a run still current.
    screen = Screen("#/dashboard")
    screen.hash.after_read = ["#/runs/abc/summary"]
    seen = _agent(screen, ["home"])
    asyncio.run(page_mod.ensure_dashboard(screen))
    assert seen == ["10.14.19.116"]
    assert screen.hash.route == "#/dashboard"


def _protocol_list(screen, on_wait):
    async def wait_for_timeout(_ms):
        return None

    class _Text:
        async def wait_for(self, **_kwargs):
            on_wait()

    screen.hash.wait_for_timeout = wait_for_timeout
    screen.hash.get_by_text = lambda *_args, **_kwargs: _Text()


def test_reset_survives_late_dashboard_navigation():
    # A second "Return to dashboard" tap settles after the driver opened #/protocols.
    screen = Screen("#/runs/abc/summary")
    seen = _agent(screen, ["home"])
    waits = []

    def on_wait():
        waits.append(screen.hash.route)
        if len(waits) == 1:
            screen.hash.route = "#/dashboard"

    _protocol_list(screen, on_wait)
    asyncio.run(page_mod.reset(screen))
    assert seen == ["10.14.19.116"]
    assert len(waits) == 2
    assert screen.hash.route == "#/protocols"


def test_reset_retries_when_protocol_list_never_loads():
    screen = Screen("#/dashboard")
    seen = _agent(screen, ["home"])
    waits = []

    def on_wait():
        waits.append(1)
        if len(waits) == 1:
            raise TimeoutError("Date Added not visible")

    _protocol_list(screen, on_wait)
    asyncio.run(page_mod.reset(screen))
    # Stuck on an empty #/protocols: an agent takes it home, then the list is opened again.
    assert seen == ["10.14.19.116"]
    assert len(waits) == 2
    assert screen.hash.route == "#/protocols"


def test_jira_failure_is_logged():
    calls = []

    async def boom(ip, **_kwargs):
        calls.append(ip)
        raise RuntimeError("unknown encoding: cp437")

    real = page_mod.agent_runner.jira_agent
    page_mod.agent_runner.jira_agent = boom
    try:
        asyncio.run(page_mod.agent_runner.file_jira("10.14.19.116"))
    finally:
        page_mod.agent_runner.jira_agent = real
    assert calls == ["10.14.19.116"]


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")


if __name__ == "__main__":
    main()
