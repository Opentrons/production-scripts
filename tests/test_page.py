"""python tests/test_page.py"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils import page as page_mod


class _Browser:
    def __init__(self, screen):
        self.screen = screen

    async def close(self):
        self.screen.closed = True


class _Inner:
    def __init__(self, screen):
        self.context = type("C", (), {"browser": _Browser(screen)})()


class _Hash:
    def __init__(self, route):
        self.route = route
        self.waits = 0

    async def evaluate(self, script, *_args):
        del script, _args
        return self.route

    async def wait_for_function(self, script, timeout=0):
        del script, timeout
        self.waits += 1
        self.route = "#/dashboard"


class Screen:
    def __init__(self, route):
        self.robot_ip = "10.14.19.116"
        self.hash = _Hash(route)
        self._page = _Inner(self)
        self.closed = False
        self.opens = 0

    def __getattr__(self, name):
        return getattr(self.hash, name)

    async def open(self):
        self.opens += 1
        self._page = _Inner(self)


def test_hash():
    assert page_mod.is_dashboard("#/dashboard")
    assert not page_mod.is_dashboard("#/protocols")
    assert not page_mod.is_dashboard("#/runs/abc")


def test_already_home():
    screen = Screen("#/dashboard")

    async def boom(*_args, **_kwargs):
        raise AssertionError("agent")

    page_mod.agent_runner.dashboard_agent = boom
    asyncio.run(page_mod.ensure_dashboard(screen))
    assert screen.opens == 0
    assert not screen.closed


def test_sends_agent():
    screen = Screen("#/protocols")
    seen = []

    async def agent(ip, **_kwargs):
        seen.append(ip)

    page_mod.agent_runner.dashboard_agent = agent
    asyncio.run(page_mod.ensure_dashboard(screen))
    assert seen == ["10.14.19.116"]
    assert screen.closed
    assert screen.opens == 1
    assert screen.hash.waits == 1


def test_reset_spawns_agent():
    screen = Screen("#/runs/abc/summary")
    seen = []

    async def agent(ip, **_kwargs):
        seen.append(ip)
        screen.hash.route = "#/dashboard"

    async def wait_for_timeout(_ms):
        return None

    class _Text:
        async def wait_for(self, **_kwargs):
            return None

    page_mod.agent_runner.dashboard_agent = agent
    screen.hash.wait_for_timeout = wait_for_timeout
    screen.hash.get_by_text = lambda *_args, **_kwargs: _Text()
    asyncio.run(page_mod.reset(screen))
    assert seen == ["10.14.19.116"]
    assert screen.hash.route == "#/dashboard"


def main():
    test_hash()
    test_already_home()
    test_sends_agent()
    test_reset_spawns_agent()
    print("ok")


if __name__ == "__main__":
    main()
