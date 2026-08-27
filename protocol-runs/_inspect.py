import asyncio

from playwright.async_api import async_playwright

CDP_URL = "http://10.14.19.71:9223"


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]
        print("URL:", page.url)
        print("HASH:", await page.evaluate("window.location.hash"))
        print("VIEWPORT:", await page.evaluate("[innerWidth, innerHeight]"))
        print("--- VISIBLE TEXT ---")
        print(await page.locator("body").inner_text())
        print("--- BUTTONS ---")
        for i in range(await page.get_by_role("button").count()):
            b = page.get_by_role("button").nth(i)
            try:
                print(
                    repr(await b.get_attribute("aria-label")),
                    repr((await b.inner_text())[:60]),
                    await b.is_visible(),
                )
            except Exception as e:
                print("err", e)
        print("--- MATCHES for offsets-ish text ---")
        for t in [
            "Apply offsets",
            "Labware Offsets",
            "Confirm values",
            "Start setup",
            "Apply Offsets",
            "offsets",
        ]:
            loc = page.get_by_text(t, exact=True)
            print(f"{t!r}: count={await loc.count()}")
        await page.screenshot(path="_screen.png")
        print("screenshot -> _screen.png")


asyncio.run(main())
