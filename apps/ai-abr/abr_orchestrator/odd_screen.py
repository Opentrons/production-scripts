"""Relay between a browser and a robot touchscreen's CDP page: screencast frames out, pointer input in."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json

_MOUSE = {"down": "mousePressed", "move": "mouseMoved", "up": "mouseReleased"}
_SCREENCAST = {"format": "jpeg", "quality": 70, "maxWidth": 1024, "maxHeight": 600}


def _num(value) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0


def cdp_input(message: dict) -> tuple[str, dict] | None:
    """One browser pointer message as a CDP Input command, or None when it is not one."""
    kind = message.get("type")
    x, y = _num(message.get("x")), _num(message.get("y"))
    if kind == "mouse" and message.get("event") in _MOUSE:
        event = _MOUSE[message["event"]]
        params = {"type": event, "x": x, "y": y, "button": "left", "buttons": 0 if event == "mouseReleased" else 1}
        if event != "mouseMoved":
            params["clickCount"] = 1
        return "Input.dispatchMouseEvent", params
    if kind == "wheel":
        return "Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "deltaX": 0, "deltaY": _num(message.get("dy"))}
    return None


async def relay(cdp, browser, control: bool) -> None:
    """Run until either side closes. `cdp` is a websockets client; `browser` is a Starlette WebSocket."""
    ids = itertools.count(1)

    async def call(method: str, params: dict | None = None) -> None:
        await cdp.send(json.dumps({"id": next(ids), "method": method, "params": params or {}}))

    async def robot_to_browser() -> None:
        async for raw in cdp:
            message = json.loads(raw)
            method, params = message.get("method"), message.get("params") or {}
            if method == "Page.screencastFrame":
                meta = params.get("metadata") or {}
                await browser.send_json({"type": "frame", "data": params.get("data"), "w": meta.get("deviceWidth"), "h": meta.get("deviceHeight")})
                await call("Page.screencastFrameAck", {"sessionId": params.get("sessionId")})
            elif method in ("Page.navigatedWithinDocument", "Page.frameNavigated"):
                url = params.get("url") or (params.get("frame") or {}).get("url") or ""
                if "#" in url:
                    await browser.send_json({"type": "route", "route": url.split("#", 1)[1]})

    async def browser_to_robot() -> None:
        while True:
            command = cdp_input(await browser.receive_json())
            if control and command:
                await call(*command)

    await call("Page.enable")
    await call("Page.startScreencast", _SCREENCAST)
    tasks = [asyncio.create_task(robot_to_browser()), asyncio.create_task(browser_to_robot())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        with contextlib.suppress(Exception):
            await call("Page.stopScreencast")
        for task in tasks:
            with contextlib.suppress(BaseException):
                await task
