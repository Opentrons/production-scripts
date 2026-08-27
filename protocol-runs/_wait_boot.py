import asyncio

from playwright.async_api import async_playwright

CDP_URL = "http://10.14.19.71:9223"


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]
        for i in range(40):
            txt = (await page.locator("body").inner_text()).strip()
            h = await page.evaluate("window.location.hash")
            print(f"t={i * 3}s hash={h} textlen={len(txt)} {txt.replace(chr(10), ' | ')[:200]}")
            if txt:
                break
            await page.wait_for_timeout(3000)
        await page.screenshot(path="_booted.png")


asyncio.run(main())
