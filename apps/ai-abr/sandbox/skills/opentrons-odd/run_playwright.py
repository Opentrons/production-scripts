from playwright.sync_api import sync_playwright
import time

CDP_URL = "http://10.14.19.173:9223"
PROTOCOL = "PCR Protocol with TC Auto Sealing Lid ABR OFF"


def goto_route(page, route):
    """Detail and wizard screens have no top nav, so drive the hash router directly."""
    page.evaluate("route => window.location.hash = route", route)
    page.wait_for_timeout(1500)


def tap(page, target, exact=True):
    """Tap an ODD element by visible text or an already-narrowed locator."""
    if isinstance(target, str):
        target = page.get_by_text(target, exact=exact).first
    target.wait_for(state="visible", timeout=10_000)
    target.scroll_into_view_if_needed()
    box = target.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_timeout(1500)


def protocol_row(page, name, date_added):
    """Protocol names repeat, so pick the row whose Date Added column matches."""
    cells = page.get_by_text(name, exact=True)
    for i in range(cells.count()):
        row = cells.nth(i).locator("xpath=ancestor::div[2]")
        if date_added in row.inner_text():
            return row
    raise LookupError(f"no {name!r} row with Date Added {date_added!r}")

def reverse_abr2_protocol(page):
    row = protocol_row(page, "Reverse ABR2 PCR Protocol", "8/5/26")
    tap(page, row)
    tap(page, "Start setup")
    tap(page, "CSV File")
    tap(page, "2_samplevols.csv")
    tap(page, page.get_by_role("button", name="Back to previous page"))
    tap(page, page.get_by_role("button", name="Confirm values"))
    play = page.get_by_role("button", name="play")
    play.wait_for(state="visible", timeout=10_000)
    tap(page, play)
    start = page.get_by_role("button", name="Start run")
    start.wait_for(state="visible", timeout=10_000)
    tap(page, start)

def start_abr2(page):
    row = protocol_row(page, PROTOCOL, "8/7/26")
    tap(page, row)
    tap(page, "Start setup")
    tap(page, "CSV File")
    tap(page, "2_samplevols.csv")
    page.get_by_text("Confirm values", exact=True).first.wait_for(
            state="visible", timeout=10_000
        )

def reset(page):
    page.mouse.click(40, 41)
    tap(page, "Return to dashboard")


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]

        goto_route(page, "#/protocols")
        while True:
            start_abr2(page)
            reset(page)
            time.sleep(10)
            reverse_abr2_protocol(page)
            reset(page)
            time.sleep(10)
        browser.close()


if __name__ == "__main__":
    main()
