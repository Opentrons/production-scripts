from playwright.sync_api import sync_playwright

CDP_URL = "http://10.14.19.113:9223"
START_PROTOCOL = "ABR14 fill column A1"
REVERSE_PROTOCOL = "ABR14 empty column A1"

def goto_route(page, route):
    page.evaluate("route => window.location.hash = route", route)
    page.wait_for_timeout(1500)


def tap(page, target, exact=True):
    if isinstance(target, str):
        target = page.get_by_text(target, exact=exact).first
    target.wait_for(state="visible", timeout=10_000)
    target.scroll_into_view_if_needed()
    box = target.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_timeout(1500)


def protocol_row(page, name, date_added):
    cells = page.get_by_text(name, exact=True)
    for i in range(cells.count()):
        row = cells.nth(i).locator("xpath=ancestor::div[2]")
        if date_added in row.inner_text():
            return row
    raise LookupError(f"no {name!r} row with Date Added {date_added!r}")

def reverse(page):
    row = protocol_row(page, REVERSE_PROTOCOL, "8/7/26")
    tap(page, row)
    tap(page, "Start setup")
    play = page.get_by_role("button", name="play")
    play.wait_for(state="visible", timeout=10_000)
    tap(page, play)
    start = page.get_by_role("button", name="Start run")
    start.wait_for(state="visible", timeout=10_000)
    tap(page, start)

def start(page):
    row = protocol_row(page, START_PROTOCOL, "8/7/26")
    tap(page, row)
    tap(page, "Start setup")
    play = page.get_by_role("button", name="play")
    play.wait_for(state="visible", timeout=10_000)
    tap(page, play)
    start = page.get_by_role("button", name="Start run")
    start.wait_for(state="visible", timeout=10_000)
    tap(page, start)

def wait_for_run_complete(page, timeout=600_000):
    page.get_by_text("Run completed", exact=True).wait_for(
        state="visible", timeout=timeout
    )
    page.mouse.click(40, 41)
    page.get_by_text("Return to dashboard", exact=True).wait_for(
        state="visible", timeout=30_000
    )

def error(page):
    if page.get_by_text("Error", exact=True).is_visible():
        return True
    return False


def reset(page):
    tap(page, "Return to dashboard")
    goto_route(page, "#/protocols")


def run():
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(CDP_URL)
        page = browser.contexts[0].pages[0]

        goto_route(page, "#/protocols")
        while True:
            start(page)
            wait_for_run_complete(page)
            reset(page)
            reverse(page)
            wait_for_run_complete(page)
            reset(page)
        browser.close()


if __name__ == "__main__":
    run()
