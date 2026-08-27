import asyncio

from playwright.async_api import async_playwright

CDP_URL = "http://10.14.19.71:9223"


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]
        print("HASH:", await page.evaluate("window.location.hash"))

        for t in ["Apply offsets", "Labware Offsets", "Labware Position Check"]:
            loc = page.get_by_text(t, exact=True)
            n = await loc.count()
            print(f"\n{t!r}: count={n}")
            for i in range(n):
                el = loc.nth(i)
                print(
                    "   visible=",
                    await el.is_visible(),
                    "box=",
                    await el.bounding_box(),
                    "html=",
                    (await el.evaluate("e => e.outerHTML"))[:200],
                )

        print("\n--- outerHTML of Apply offsets button ---")
        btn = page.get_by_role("button", name="Apply offsets")
        print("count:", await btn.count())
        if await btn.count():
            print((await btn.first.evaluate("e => e.outerHTML"))[:1000])


asyncio.run(main())
