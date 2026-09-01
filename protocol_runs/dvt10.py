import re
from contextlib import asynccontextmanager
import asyncio
from agent import agent_runner
from playwright.async_api import async_playwright
from logs.token_count import calculate_cost

ROBOT_IP = "10.14.19.113"
CDP_URL = f"http://{ROBOT_IP}:9223"
START_PROTOCOL = "Liquid Set up for ABR10"
REVERSE_PROTOCOL = "Reverse Liquid Set up for ABR10"


async def goto_route(page, route):
    await page.evaluate("route => window.location.hash = route", route)
    await page.wait_for_timeout(1500)


async def tap(page, target, exact=True):
    if isinstance(target, str):
        target = page.get_by_text(target, exact=exact).first
    await target.wait_for(state="visible", timeout=100_000)
    await target.scroll_into_view_if_needed()
    box = await target.bounding_box()
    await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    await page.wait_for_timeout(1500)


async def protocol_row(page, name, date_added, timeout=60_000):
    cells = page.get_by_text(name, exact=True)
    await cells.first.wait_for(state="visible", timeout=timeout)
    for i in range(await cells.count()):
        row = cells.nth(i).locator("xpath=ancestor::div[2]")
        if date_added in await row.inner_text():
            return row
    raise LookupError(f"no {name!r} row with Date Added {date_added!r}")


async def reverse(page):
    row = await protocol_row(page, REVERSE_PROTOCOL, "9/1/26")
    await tap(page, row)
    await tap(page, "Start setup")
    # await tap(page, "Confirm values")
    # offsets = page.get_by_text("Labware Offsets", exact=True)
    # await offsets.wait_for(state="visible", timeout=100_000)
    # await tap(page, offsets)
    # await tap(page, "Apply offsets")
    play = page.get_by_role("button", name="play")
    await play.wait_for(state="visible", timeout=10_000)
    await tap(page, play)
    start_btn = page.get_by_role("button", name="Start run").first
    await start_btn.wait_for(state="visible", timeout=10_000)
    await tap(page, start_btn)
    # proceed_btn = page.get_by_role("button", name="Proceed to run").first
    # await proceed_btn.wait_for(state="visible", timeout=10_000)
    # await tap(page, proceed_btn)


async def start(page):
    row = await protocol_row(page, START_PROTOCOL, "9/1/26")
    await tap(page, row)
    await tap(page, "Start setup")
    #await tap(page, "Confirm values")
    # offsets = page.get_by_text("Labware Offsets", exact=True)
    # await offsets.wait_for(state="visible", timeout=100_000)
    # await tap(page, offsets)
    # await tap(page, "Apply offsets")
    play = page.get_by_role("button", name="play")
    await play.wait_for(state="visible", timeout=100_000)
    await tap(page, play)
    start_btn = page.get_by_role("button", name="Start run").first
    await start_btn.wait_for(state="visible", timeout=10_000)
    await tap(page, start_btn)
    # proceed_btn = page.get_by_role("button", name="Proceed to run").first
    # await proceed_btn.wait_for(state="visible", timeout=10_000)
    # await tap(page, proceed_btn)


async def error(page):
    return await page.get_by_text("Launch recovery mode", exact=True).is_visible()


async def reset(page):
    await tap(page, "Return to dashboard")
    # The tap only kicks off an async dismiss of the current run; the app calls
    # navigate('/dashboard') when that settles, which clobbers any route we set
    # in the meantime. Let it land before hash-routing away.
    await page.wait_for_function(
        "() => window.location.hash.startsWith('#/dashboard')", timeout=180_000
    )
    await goto_route(page, "#/protocols")
    # The list renders an empty state until useAllProtocolsQuery resolves.
    await page.get_by_text("Date Added", exact=True).wait_for(
        state="visible", timeout=60_000
    )


async def wait_for_run_outcome(page, timeout=0) -> str:
    # timeout=0: wait indefinitely until the run finishes or errors
    # The summary header is one of "Run completed", "Run completed with
    # warnings", "Run failed", "Run canceled" or "Run canceled with errors".
    summary = page.get_by_text(re.compile(r"^Run (completed|failed|canceled)")).first
    errored = page.get_by_text("Launch recovery mode", exact=True)
    await summary.or_(errored).first.wait_for(state="visible", timeout=timeout)
    if await error(page):
        return "error"
    header = (await summary.inner_text()).strip()
    await page.mouse.click(40, 41)
    await page.get_by_text("Return to dashboard", exact=True).wait_for(
        state="visible", timeout=30_000
    )
    return "completed" if header.startswith("Run completed") else "error"


async def wait_for_run_complete(page, timeout=0):
    outcome = await wait_for_run_outcome(page, timeout=timeout)
    #if outcome == "error":
        # print("Run ended on Error screen. Spawning Jira summary agent")
        # response = await agent_runner.jira_agent(ROBOT_IP)
        # usage = response.context_wrapper.usage
        # total_cost, input_tokens, output_tokens = calculate_cost(usage)
        # print(f"Total cost: ${total_cost:.6f}")
        # print(f"Input tokens: {input_tokens}")
        # print(f"Output tokens: {output_tokens}")   
        # answer = input("Run ended on Error screen. Continue [y/n]? ").strip().lower()
        # if answer not in ("y", "yes"):
        #     raise SystemExit("terminated by user after error")
    # response = await agent_runner.summary_agent(ROBOT_IP)
    # usage = response.context_wrapper.usage
    # total_cost, input_tokens, output_tokens = calculate_cost(usage)
    # print(f"Total cost: ${total_cost:.6f}")
    # print(f"Input tokens: {input_tokens}")
    # print(f"Output tokens: {output_tokens}")


@asynccontextmanager
async def connect():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]
        await goto_route(page, "#/protocols")
        yield page


async def run():
    async with connect() as page:
        #pending = set()
        # def _spawn_summary():
        #     try:
        #         print("Spawning summary agent")
        #         task = asyncio.create_task(agent_runner.summary_agent(ROBOT_IP))
        #         pending.add(task)
        #         task.add_done_callback(pending.discard)
        #     except Exception as e:
        #         print(f"Error spawning summary agent: {e}")

        while True:
            await start(page)
            await wait_for_run_complete(page)
            #_spawn_summary()
            await reset(page)
            await reverse(page)
            await wait_for_run_complete(page)
            #_spawn_summary()
            await reset(page)


if __name__ == "__main__":
    asyncio.run(run())
