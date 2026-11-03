"""python tests/test_odd_screen.py"""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from abr_orchestrator.odd_screen import cdp_input, relay


class Cdp:
    def __init__(self, events):
        self.events = events
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    def __aiter__(self):
        return self._events()

    async def _events(self):
        for event in self.events:
            yield json.dumps(event)
        await asyncio.sleep(0.05)


class Browser:
    def __init__(self, inputs):
        self.inputs = list(inputs)
        self.sent = []

    async def send_json(self, message):
        self.sent.append(message)

    async def receive_json(self):
        if not self.inputs:
            await asyncio.sleep(10)
        return self.inputs.pop(0)


FRAME = {"method": "Page.screencastFrame", "params": {"data": "abc", "sessionId": 7, "metadata": {"deviceWidth": 1024, "deviceHeight": 600}}}
NAV = {"method": "Page.navigatedWithinDocument", "params": {"url": "file:///opt/app/index.html#/protocols"}}
TAP = [{"type": "mouse", "event": "down", "x": 10, "y": 20}, {"type": "mouse", "event": "up", "x": 10, "y": 20}]


async def _relay(control):
    cdp, browser = Cdp([FRAME, NAV]), Browser(TAP)
    await relay(cdp, browser, control)
    methods = [m["method"] for m in cdp.sent]
    assert methods[:2] == ["Page.enable", "Page.startScreencast"]
    assert methods[-1] == "Page.stopScreencast"
    assert next(m for m in cdp.sent if m["method"] == "Page.screencastFrameAck")["params"] == {"sessionId": 7}
    assert browser.sent == [{"type": "frame", "data": "abc", "w": 1024, "h": 600}, {"type": "route", "route": "/protocols"}]
    return [m["params"]["type"] for m in cdp.sent if m["method"] == "Input.dispatchMouseEvent"]


def main():
    assert cdp_input({"type": "mouse", "event": "down", "x": 5, "y": 6}) == (
        "Input.dispatchMouseEvent",
        {"type": "mousePressed", "x": 5.0, "y": 6.0, "button": "left", "buttons": 1, "clickCount": 1},
    )
    assert cdp_input({"type": "mouse", "event": "move", "x": 5, "y": 6})[1]["buttons"] == 1
    assert cdp_input({"type": "wheel", "x": 1, "y": 2, "dy": 120})[1] == {"type": "mouseWheel", "x": 1.0, "y": 2.0, "deltaX": 0, "deltaY": 120.0}
    assert cdp_input({"type": "key", "key": "a"}) is None
    assert cdp_input({"type": "mouse", "event": "down", "x": "1; drop"})[1]["x"] == 0.0
    assert asyncio.run(_relay(True)) == ["mousePressed", "mouseReleased"]
    assert asyncio.run(_relay(False)) == [], "view-only users cannot tap"
    print("ok")


if __name__ == "__main__":
    main()
