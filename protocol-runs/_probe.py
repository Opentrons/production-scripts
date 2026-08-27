import asyncio

from playwright.async_api import async_playwright

CDP_URL = "http://10.14.19.71:9223"


async def dump(page, label):
    print(f"=== {label} ===")
    print("HASH:", await page.evaluate("window.location.hash"))
    print(await page.locator("body").inner_text())
    print("--- buttons ---")
    btns = page.get_by_role("button")
    for i in range(await btns.count()):
        b = btns.nth(i)
        print(
            i,
            repr(await b.get_attribute("aria-label")),
            repr((await b.inner_text())[:80]),
            await b.is_visible(),
        )
    print()


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]

        offsets = page.get_by_text("Labware Offsets", exact=True)
        await offsets.wait_for(state="visible", timeout=15_000)
        box = await offsets.bounding_box()
        print("Labware Offsets <p> box:", box)
        await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        await page.wait_for_timeout(2500)
        await dump(page, "after tapping Labware Offsets text")
        await page.screenshot(path="_screen2.png")


asyncio.run(main())
