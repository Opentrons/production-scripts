import re
from contextlib import asynccontextmanager

from playwright.async_api import async_playwright


@asynccontextmanager
async def connect(robot_ip):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.connect_over_cdp(f"http://{robot_ip}:9223")
        page = browser.contexts[0].pages[0]
        await goto_route(page, "#/protocols")
        yield page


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
    await page.mouse.click(40, 41)
    await page.wait_for_timeout(60_000)
    await page.mouse.click(40, 41)
    await page.get_by_text("Return to dashboard", exact=True).wait_for(
        state="visible", timeout=300_000
    )
    return "completed" if header.startswith("Run completed") else "error"


async def reset(page):
    await tap(page, "Return to dashboard")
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
