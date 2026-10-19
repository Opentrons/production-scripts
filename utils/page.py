import asyncio
import os
import re
import traceback
from contextlib import asynccontextmanager

from playwright.async_api import async_playwright

from agent import agent_runner


class _Screen:
    def __init__(self, playwright, robot_ip):
        self.playwright = playwright
        self.robot_ip = robot_ip
        self._page = None

    async def open(self):
        browser = await self.playwright.chromium.connect_over_cdp(
            f"http://{self.robot_ip}:9223"
        )
        self._page = browser.contexts[0].pages[0]

    def __getattr__(self, name):
        return getattr(self._page, name)


RETRY_S = 5
# Dashboard agents that keep failing (for example before their first turn) back off to this.
MAX_RETRY_S = 600
# After "Return to dashboard" the app only navigates once the run dismiss settles.
SETTLE_MS = 30_000
# A second "Return to dashboard" tap navigates again when its dismiss settles, which
# clobbers any route set in the meantime. The dashboard must hold this long first.
STABLE_S = 5
# A screen no agent can clear (door open, hardware fault) needs a person, not more agents.
MAX_DASHBOARD_AGENTS = int(os.environ.get("ABR_MAX_DASHBOARD_AGENTS", 10))


class DashboardError(RuntimeError):
    """The display never reached #/dashboard, even after MAX_DASHBOARD_AGENTS agents."""


def is_dashboard(route: str) -> bool:
    return str(route).startswith("#/dashboard")


async def _disconnect(page):
    if page._page is None:
        return
    try:
        await page._page.context.browser.close()
    except Exception:
        traceback.print_exc()
    page._page = None


async def _route(page) -> str:
    """The current hash. Reconnects until the robot answers."""
    while True:
        try:
            if page._page is None:
                await page.open()
            return await page.evaluate("() => window.location.hash")
        except Exception:
            print(f"cannot read the route on {page.robot_ip}; retrying", flush=True)
            traceback.print_exc()
            await _disconnect(page)
            await asyncio.sleep(RETRY_S)


async def ensure_dashboard(page):
    """Every driver starts on #/dashboard. Dashboard agents are spawned until it is there.

    Each agent is cancelled as soon as the route is #/dashboard. An agent that ends
    any other way (final answer, max turns, error) is replaced by a new one, up to
    MAX_DASHBOARD_AGENTS; then DashboardError stops the driver for a person.
    """
    attempt = failures = 0
    while True:
        route = await _route(page)
        if is_dashboard(route):
            await asyncio.sleep(STABLE_S)
            route = await _route(page)
            if is_dashboard(route):
                return
        if attempt >= MAX_DASHBOARD_AGENTS:
            raise DashboardError(
                f"{page.robot_ip} is still on {route} after {attempt} dashboard agents; it needs a person"
            )
        attempt += 1
        print(f"{page.robot_ip} is on {route}; dashboard agent attempt {attempt}", flush=True)
        # The dashboard agent attaches over CDP itself. Drop our connection first.
        await _disconnect(page)
        try:
            await agent_runner.dashboard_agent(page.robot_ip)
            failures = 0
        except Exception as e:
            failures += 1
            wait = min(RETRY_S * 2 ** (failures - 1), MAX_RETRY_S)
            print(f"dashboard agent failed ({failures} in a row): {type(e).__name__}: {e}; next one in {wait}s", flush=True)
            traceback.print_exc()
            await asyncio.sleep(wait)
        try:
            await page.open()
            await page.wait_for_function(
                "() => window.location.hash.startsWith('#/dashboard')",
                timeout=SETTLE_MS,
            )
        except Exception:
            await _disconnect(page)


async def send_screen_agent(page, goal: str) -> None:
    """Hand the display to a screen agent for one goal, then attach again. A failed agent is logged."""
    route = await _route(page)
    print(f"{page.robot_ip} is on {route}; screen agent: {goal}", flush=True)
    await _disconnect(page)
    try:
        await agent_runner.screen_agent(page.robot_ip, f"{goal}\nThe route was {route} when you were sent.")
    except Exception:
        print("screen agent failed; the driver tries the step again", flush=True)
        traceback.print_exc()
    await _route(page)


async def on_run_screen(page) -> bool:
    return "#/runs/" in str(await _route(page))


@asynccontextmanager
async def connect(robot_ip, reset_first=True):
    """reset_first=False attaches without touching the screen, for a driver resuming mid-run."""
    async with async_playwright() as playwright:
        screen = _Screen(playwright, robot_ip)
        try:
            if reset_first:
                await reset(screen)
            else:
                await _route(screen)
            yield screen
        finally:
            if screen._page is not None:
                await screen._page.context.browser.close()


async def goto_route(page, route):
    await page.evaluate("route => window.location.hash = route", route)
    await page.wait_for_timeout(1500)


async def tap(page, target, exact=True, timeout=300_000):
    if isinstance(target, str):
        target = page.get_by_text(target, exact=exact).first
    await target.wait_for(state="visible", timeout=timeout)
    await target.scroll_into_view_if_needed(timeout=timeout)
    box = await target.bounding_box(timeout=timeout)
    await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    await page.wait_for_timeout(1500)


async def protocol_row(page, name, date_added, timeout=300_000):
    cells = page.get_by_text(name, exact=True)
    await cells.first.wait_for(state="visible", timeout=timeout)
    seen = []
    for i in range(await cells.count()):
        row = cells.nth(i).locator("xpath=ancestor::div[2]")
        text = await row.inner_text()
        if date_added in text:
            return row
        seen.append(" ".join(text.split())[:160])
    raise LookupError(f"no {name!r} row with Date Added {date_added!r}; rows with that name: {seen}")


async def errored(page):
    return await page.get_by_text("Launch recovery mode", exact=True).is_visible()


async def wait_for_run_outcome(page, timeout=0) -> str:
    """"completed", "error" (failed or canceled summary), or "recovery" (paused in error recovery).

    timeout=0 waits until one of those is on screen. The summary header is one of "Run completed",
    "Run completed with warnings", "Run failed", "Run canceled" or "Run canceled with errors".
    """
    summary = page.get_by_text(re.compile(r"^Run (completed|failed|canceled)")).first
    recovery = page.get_by_text("Launch recovery mode", exact=True)
    await summary.or_(recovery).first.wait_for(state="visible", timeout=timeout)
    if await errored(page):
        return "recovery"
    header = (await summary.inner_text()).strip()
    return "completed" if header.startswith("Run completed") else "error"


async def reset(page):
    """Get to #/dashboard (spawning dashboard agents as needed), then open the protocol list."""
    while True:
        await ensure_dashboard(page)
        try:
            await goto_route(page, "#/protocols")
            # The list renders an empty state until useAllProtocolsQuery resolves.
            await page.get_by_text("Date Added", exact=True).wait_for(
                state="visible", timeout=60_000
            )
            if str(await page.evaluate("() => window.location.hash")).startswith("#/protocols"):
                return
        except Exception:
            traceback.print_exc()
        print(f"{page.robot_ip} left #/protocols; returning to the dashboard", flush=True)
