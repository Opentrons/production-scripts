import re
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


def is_dashboard(route: str) -> bool:
    return str(route).startswith("#/dashboard")


async def ensure_dashboard(page):
    """Every driver starts on #/dashboard. The dashboard agent gets it there."""
    route = await page.evaluate("() => window.location.hash")
    if is_dashboard(route):
        return
    # The dashboard agent attaches over CDP itself. Drop our connection first.
    await page._page.context.browser.close()
    page._page = None
    try:
        await agent_runner.dashboard_agent(page.robot_ip)
    finally:
        if page._page is None:
            await page.open()
    await page.wait_for_function(
        "() => window.location.hash.startsWith('#/dashboard')",
        timeout=300_000,
    )


@asynccontextmanager
async def connect(robot_ip):
    async with async_playwright() as playwright:
        screen = _Screen(playwright, robot_ip)
        await screen.open()
        try:
            await ensure_dashboard(screen)
            await goto_route(screen, "#/protocols")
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
    for i in range(await cells.count()):
        row = cells.nth(i).locator("xpath=ancestor::div[2]")
        if date_added in await row.inner_text():
            return row
    raise LookupError(f"no {name!r} row with Date Added {date_added!r}")


async def errored(page):
    return await page.get_by_text("Launch recovery mode", exact=True).is_visible()


async def _click_return_to_dashboard(page) -> bool:
    button = page.get_by_text("Return to dashboard", exact=True).first
    try:
        await button.wait_for(state="visible", timeout=5_000)
        await tap(page, button, timeout=5_000)
        await page.wait_for_function(
            "() => window.location.hash.startsWith('#/dashboard')",
            timeout=30_000,
        )
    except Exception:
        return False
    return True


async def wait_for_run_outcome(page, timeout=0) -> str:
    # timeout=0: wait indefinitely until the run finishes or errors
    # The summary header is one of "Run completed", "Run completed with
    # warnings", "Run failed", "Run canceled" or "Run canceled with errors".
    summary = page.get_by_text(re.compile(r"^Run (completed|failed|canceled)")).first
    recovery = page.get_by_text("Launch recovery mode", exact=True)
    await summary.or_(recovery).first.wait_for(state="visible", timeout=timeout)
    if await errored(page):
        return "error"
    header = (await summary.inner_text()).strip()
    return "completed" if header.startswith("Run completed") else "error"


async def reset(page):
    if not await _click_return_to_dashboard(page):
        await page._page.context.browser.close()
        page._page = None
        try:
            await agent_runner.dashboard_agent(page.robot_ip)
        finally:
            if page._page is None:
                await page.open()
    # The tap only kicks off an async dismiss of the current run; the app calls
    # navigate('/dashboard') when that settles, which clobbers any route we set
    # in the meantime. Let it land before hash-routing away.
    await page.wait_for_function(
        "() => window.location.hash.startsWith('#/dashboard')", timeout=300_000
    )
    await goto_route(page, "#/protocols")
    # The list renders an empty state until useAllProtocolsQuery resolves.
    await page.get_by_text("Date Added", exact=True).wait_for(
        state="visible", timeout=300_000
    )
