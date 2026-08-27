import asyncio

from playwright.async_api import async_playwright

CDP_URL = "http://10.14.19.71:9223"


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]
        print("hash before reload:", await page.evaluate("window.location.hash"))
        await page.reload()
        print("reloaded; watching 'Labware Offsets' row geometry as the screen fills in")

        offsets = page.get_by_text("Labware Offsets", exact=True)
        await offsets.first.wait_for(state="visible", timeout=60_000)

        for i in range(24):
            try:
                box = await offsets.first.bounding_box()
                # what element actually sits under the click point?
                cx = box["x"] + box["width"] / 2
                cy = box["y"] + box["height"] / 2
                hit = await page.evaluate(
                    """([x, y]) => {
                        const e = document.elementFromPoint(x, y);
                        if (!e) return 'NOTHING';
                        const btn = e.closest('button');
                        return (btn ? 'BUTTON: ' + btn.innerText.replace(/\\n/g, ' / ')
                                    : 'NO BUTTON: <' + e.tagName + '> ' + (e.innerText || '').slice(0, 40));
                    }""",
                    [cx, cy],
                )
                print(f"t={i * 0.25:5.2f}s  y={box['y']:7.1f} h={box['h'] if 'h' in box else box['height']:5.1f}  click({cx:.0f},{cy:.0f}) -> {hit}")
            except Exception as e:
                print(f"t={i * 0.25:5.2f}s  err: {type(e).__name__}: {e}")
            await page.wait_for_timeout(250)


asyncio.run(main())
