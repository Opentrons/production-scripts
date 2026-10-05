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


async def _return_to_dashboard_tappable(page) -> bool:
    # Visible is not enough: the completion splash can sit on top of a button
    # Playwright already considers visible. A real tap only lands if the button
    # (or something inside it) is the element under the pointer.
    button = page.get_by_text("Return to dashboard", exact=True).first
    if not await button.is_visible():
        return False
    box = await button.bounding_box()
    handle = await button.element_handle()
    if not box or handle is None:
        if handle is not None:
            await handle.dispose()
        return False
    try:
        x = box["x"] + box["width"] / 2
        y = box["y"] + box["height"] / 2
        return await page.evaluate(
            """([x, y, btn]) => {
                const el = document.elementFromPoint(x, y);
                return !!el && (el === btn || btn.contains(el));
            }""",
            [x, y, handle],
        )
    finally:
        await handle.dispose()


async def _wait_until_tappable(page, timeout_ms, step_ms=250) -> bool:
    elapsed = 0
    while elapsed <= timeout_ms:
        if await _return_to_dashboard_tappable(page):
            return True
        await page.wait_for_timeout(step_ms)
        elapsed += step_ms
    return False


async def reveal_return_to_dashboard(page):
    # The summary close control (top-left) is what uncovers "Return to dashboard".
    # Some runs need one tap and some need two. A further tap, once the button
    # is the hit target, dismisses the summary, so stop at the first tap that
    # actually reveals it.
    if await _wait_until_tappable(page, 1_000):
        return
    for _ in range(2):
        await page.mouse.click(40, 41)
        if await _wait_until_tappable(page, 5_000):
            return
    if not await _wait_until_tappable(page, 300_000):
        raise TimeoutError("Return to dashboard did not become tappable")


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
    await reveal_return_to_dashboard(page)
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
