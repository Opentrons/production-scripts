import asyncio

from playwright.async_api import async_playwright

CDP_URL = "http://10.14.19.71:9223"


async def state(page, label):
    txt = await page.locator("body").inner_text()
    print(f"[{label}] hash={await page.evaluate('window.location.hash')} textlen={len(txt)}")
    print("   ", txt.replace("\n\n", " | ")[:400])


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]
        await state(page, "now")

        # The ODD app renders nothing when boot-loading straight into a run route.
        # Send it to the dashboard root and re-mount from there.
        await page.evaluate("window.location.hash = '#/dashboard'")
        await page.wait_for_timeout(2000)
        await state(page, "after hash -> dashboard")

        if len((await page.locator("body").inner_text()).strip()) == 0:
            await page.reload()
            await page.wait_for_timeout(6000)
            await state(page, "after reload at dashboard")

        await page.screenshot(path="_restored.png")


asyncio.run(main())
