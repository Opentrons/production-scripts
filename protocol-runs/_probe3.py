import asyncio

from playwright.async_api import async_playwright

CDP_URL = "http://10.14.19.71:9223"


async def snap(page, label):
    txt = (await page.locator("body").inner_text()).replace("\n\n", " | ")
    print(f"[{label}] hash={await page.evaluate('window.location.hash')}")
    print(f"    text: {txt[:300]!r}")
    print(
        "    counts:",
        {
            t: await page.get_by_text(t, exact=True).count()
            for t in ["Labware Offsets", "Apply offsets", "Confirm values", "Parameters"]
        },
    )


async def tap(page, target, exact=True):
    if isinstance(target, str):
        target = page.get_by_text(target, exact=exact).first
    await target.wait_for(state="visible", timeout=20_000)
    await target.scroll_into_view_if_needed()
    box = await target.bounding_box()
    print(f"    click at ({box['x'] + box['width'] / 2:.0f}, {box['y'] + box['height'] / 2:.0f}) box={box}")
    await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    await page.wait_for_timeout(1500)


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]
        await snap(page, "start (offsets panel open?)")

        # close the offsets panel via its back/close chevron button
        btns = page.get_by_role("button")
        print("buttons:", await btns.count())
        b0 = btns.nth(0)
        print("btn0 html:", (await b0.evaluate("e => e.outerHTML"))[:300])
        box = await b0.bounding_box()
        await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        await page.wait_for_timeout(2000)
        await snap(page, "after closing panel")
        await page.screenshot(path="_p3_a.png")

        # Now repeat the exact failing transition several times to test flakiness
        for i in range(3):
            print(f"\n--- attempt {i} : tap Labware Offsets row ---")
            offsets = page.get_by_text("Labware Offsets", exact=True)
            await offsets.wait_for(state="visible", timeout=20_000)
            await tap(page, offsets)
            await snap(page, f"after tap #{i}")
            n = await page.get_by_text("Apply offsets", exact=True).count()
            print(f"    Apply offsets present: {n}")
            if n:
                # go back out again for the next attempt
                b0 = page.get_by_role("button").nth(0)
                box = await b0.bounding_box()
                await page.mouse.click(
                    box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                )
                await page.wait_for_timeout(2000)
                await snap(page, f"after closing #{i}")


asyncio.run(main())
