"""python tests/test_odd_browser.py

The driver code against a real Chromium. A fake touchscreen app (dashboard, protocol list,
setup flow, run screen) is served locally and Chromium exposes CDP on 127.0.0.1:9223, the
port the driver dials on a robot. Only the agents are stand-ins: they act on the screen
through their own CDP connection, as the real ones do through playwright-cli.
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["ABR_STATE_DIR"] = tempfile.mkdtemp()
os.environ["ABR_STEP_TIMEOUT_S"] = "3"

from playwright.async_api import async_playwright
from playwright.sync_api import sync_playwright

from protocol_runs import abr2
from utils import checkpoint, launch as launch_mod, page as page_mod, soak
from utils.launch import Launch, StepError

IP = "127.0.0.1"
CDP = f"http://{IP}:9223"
page_mod.STABLE_S = 0
page_mod.RETRY_S = 0

ODD = """<!doctype html><html><head><style>
  body { font-family: sans-serif; margin: 0; }
  button { display: block; width: 260px; height: 64px; margin: 8px; }
  .row { display: flex; height: 64px; align-items: center; border-bottom: 1px solid #ccc; }
  .row > div { width: 50%; }
  .modal { position: fixed; inset: 0; background: #fff; }
</style></head><body><div id="app"></div><script>
window.cfg = { protocols: [], modalBefore: null, outcome: "completed", runMs: 200 };
window.taps = []; window.launched = [];
let flow = [], at = 0, current = null, modalClosed = false, runs = {}, n = 0;
const app = () => document.getElementById("app");
const button = ([label, aria]) =>
  `<button data-tap="${label}" ${aria ? `aria-label="${aria}"` : ""}>${aria ? "" : label}</button>`;

function render() {
  const route = location.hash;
  if (route.startsWith("#/dashboard")) app().innerHTML = "<h1>Dashboard</h1>";
  else if (route === "#/protocols") {
    app().innerHTML = "<div>Date Added</div>" + cfg.protocols.map((p, i) =>
      `<div class="row" data-row="${i}"><div class="cell"><h3>${p.name}</h3></div><div>${p.date}</div></div>`).join("");
  } else if (route.startsWith("#/protocols/")) {
    const step = flow[at];
    app().innerHTML = cfg.modalBefore === step[0] && !modalClosed
      ? `<div class="modal"><p>Robot update available</p>${button(["Close"])}</div>`
      : `<h2>${current.name}</h2>${button(step)}`;
  } else if (route.startsWith("#/runs/")) {
    const id = route.split("/")[2];
    app().innerHTML = runs[id] === "done"
      ? `<h2>Run ${cfg.outcome}</h2>${button(["Return to dashboard"])}`
      : "<h2>Running</h2>";
  }
}

document.addEventListener("click", (event) => {
  const row = event.target.closest("[data-row]");
  if (row) {
    current = cfg.protocols[+row.dataset.row];
    flow = current.flow; at = 0; modalClosed = false;
    location.hash = `#/protocols/${row.dataset.row}/setup`;
    return;
  }
  const tap = event.target.closest("[data-tap]");
  if (!tap) return;
  const label = tap.dataset.tap;
  taps.push(label);
  if (label === "Close") { modalClosed = true; return render(); }
  if (label === "Return to dashboard") { location.hash = "#/dashboard"; return; }
  at += 1;
  if (at < flow.length) return render();
  const id = `r${++n}`;
  launched.push(`${current.name} ${current.date}`);
  location.hash = `#/runs/${id}/run`;
  setTimeout(() => { runs[id] = "done"; render(); }, cfg.runMs);
});
window.addEventListener("hashchange", render);
render();
</script></body></html>"""

SIMPLE = [["Start setup"], ["Confirm values"], ["Labware Offsets"], ["Apply offsets"], ["", "play"], ["Start run"], ["Proceed to run"]]
ABR2_FORWARD = [
    ["Start setup"], ["CSV File"], ["2_samplevols.csv"], ["", "Back to previous page"],
    ["Confirm values"], ["Labware Offsets"], ["Apply offsets"], ["", "play"], ["Start run"], ["Proceed to run"],
]
ABR2 = [
    {"name": abr2.START_PROTOCOL, "date": "10/13/26", "flow": ABR2_FORWARD},
    {"name": abr2.REVERSE_PROTOCOL, "date": "10/13/26", "flow": SIMPLE},
]


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = ODD.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


def _start_odd():
    server = ThreadingHTTPServer((IP, 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://{IP}:{server.server_port}/"
    with sync_playwright() as p:
        exe = Path(p.chromium.executable_path)
    if not exe.exists():  # only the headless shell is installed
        exe = next(exe.parents[5].glob("chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"))
    chrome = subprocess.Popen(
        [str(exe), "--headless", "--remote-debugging-port=9223", f"--user-data-dir={tempfile.mkdtemp()}",
         "--no-first-run", "--no-default-browser-check", "--window-size=1024,800", url + "#/dashboard"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(100):
        try:
            urllib.request.urlopen(f"{CDP}/json/version", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        raise RuntimeError("Chromium never opened CDP on 9223")
    return server, chrome, url


async def _on_screen(action):
    """Run action(page) on the display through a separate CDP connection, like an agent does."""
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP)
        try:
            return await action(browser.contexts[0].pages[0])
        finally:
            await browser.close()


def _fresh(url, **cfg):
    async def go(page):
        await page.goto(url + "#/dashboard")
        await page.reload()  # a hash-only goto keeps the app's state
        await page.evaluate("cfg => Object.assign(window.cfg, cfg)", cfg)
    asyncio.run(_on_screen(go))


def _screen_state():
    return asyncio.run(_on_screen(lambda page: page.evaluate(
        "() => ({route: location.hash, taps: window.taps, launched: window.launched})"
    )))


class Agents:
    """Stand-ins for the dashboard, screen, Jira and summary agents."""

    def __init__(self, screen_fixes=True, summary_raises=None, jira_raises=None):
        self.dashboard, self.screen, self.jira, self.summaries = [], [], [], []
        self.screen_fixes = screen_fixes
        self.summary_raises = summary_raises or {}
        self.jira_raises = jira_raises or {}

    async def dashboard_agent(self, ip, **_kwargs):
        self.dashboard.append(ip)

        async def home(page):
            back = page.get_by_text("Return to dashboard", exact=True)
            if await back.count():
                await back.click()
            else:
                await page.evaluate("() => location.hash = '#/dashboard'")
        await _on_screen(home)

    async def screen_agent(self, ip, goal, **_kwargs):
        self.screen.append(goal)
        if self.screen_fixes:
            async def close(page):
                if await page.get_by_text("Close", exact=True).count():
                    await page.get_by_text("Close", exact=True).click()
            await _on_screen(close)

    async def file_jira(self, ip):
        self.jira.append(ip)
        exc = self.jira_raises.get(len(self.jira))
        if exc:
            raise exc

    def start_summary_agent(self, ip, protocol_name=None):
        self.summaries.append(protocol_name)
        exc = self.summary_raises.get(len(self.summaries))
        if exc:
            raise exc

    def install(self):
        page_mod.agent_runner.dashboard_agent = self.dashboard_agent
        page_mod.agent_runner.screen_agent = self.screen_agent
        soak.agent_runner.file_jira = self.file_jira
        soak.agent_runner.start_summary_agent = self.start_summary_agent
        return self


class Crash(Exception):
    pass


async def _launch(launch_for):
    async with page_mod.connect(IP) as page:
        launch = launch_for(page)
        try:
            await launch.run()
        finally:
            _launch.step = launch.step


def _soak(launches, start=None):
    try:
        asyncio.run(soak.soak(IP, launches, None, start))
    except Crash as exc:
        return exc
    raise AssertionError("soak returned without the planned crash")


def test_abr2_launch_taps_the_real_setup_flow(url):
    _fresh(url, protocols=ABR2)
    Agents().install()
    asyncio.run(_launch(lambda page: abr2.launches(page)[0]))
    state = _screen_state()
    assert state["launched"] == [f"{abr2.START_PROTOCOL} 10/13/26"], state
    assert state["taps"] == [s[0] for s in ABR2_FORWARD], state["taps"]
    assert state["route"].startswith("#/runs/"), state


def test_row_is_picked_by_date_added(url):
    flow = [["Start setup"], ["", "play"], ["Start run"]]
    _fresh(url, protocols=[{"name": "P", "date": "9/21/26", "flow": flow}, {"name": "P", "date": "10/13/26", "flow": flow}])
    Agents().install()
    asyncio.run(_launch(lambda page: Launch(page, "P", "10/13/26", confirm_values=False, apply_offsets=False, proceed_to_run=False)))
    assert _screen_state()["launched"] == ["P 10/13/26"]


def test_stale_date_names_the_dates_it_saw(url):
    _fresh(url, protocols=[{"name": abr2.START_PROTOCOL, "date": "10/13/26", "flow": ABR2_FORWARD}])
    agents = Agents().install()
    try:
        asyncio.run(_launch(lambda page: Launch(page, abr2.START_PROTOCOL, "9/21/26")))
    except LookupError as exc:
        assert "Date Added '9/21/26'" in str(exc) and "10/13/26" in str(exc), exc
    else:
        raise AssertionError("expected LookupError")
    assert agents.screen == [], "a stale date is a code problem, not a screen problem"


def test_modal_over_a_control_is_cleared_by_a_screen_agent(url):
    _fresh(url, protocols=[{"name": "P", "date": "1/1/26", "flow": SIMPLE}], modalBefore="Start run")
    agents = Agents().install()
    asyncio.run(_launch(lambda page: Launch(page, "P", "1/1/26")))
    assert len(agents.screen) == 1 and "Start run" in agents.screen[0] and "#/protocols/0/setup" in agents.screen[0]
    state = _screen_state()
    assert state["launched"] == ["P 1/1/26"] and "Close" in state["taps"], state


def test_step_error_when_screen_agents_cannot_help(url):
    _fresh(url, protocols=[{"name": "P", "date": "1/1/26", "flow": SIMPLE}], modalBefore="Start run")
    agents = Agents(screen_fixes=False).install()
    try:
        asyncio.run(_launch(lambda page: Launch(page, "P", "1/1/26")))
    except StepError as exc:
        assert "Start run did not appear" in str(exc), exc
    else:
        raise AssertionError("expected StepError")
    assert len(agents.screen) == launch_mod.SCREEN_AGENTS_PER_STEP and _launch.step == "Start run"


def test_crash_at_the_end_of_forward_resumes_with_reverse(url):
    _fresh(url, protocols=ABR2)
    checkpoint.checkpoint_path(IP).unlink(missing_ok=True)
    agents = Agents(summary_raises={1: Crash("summary hook died"), 2: Crash("stop the test")}).install()
    _soak(abr2.launches)
    cp = checkpoint.load_checkpoint(IP)
    assert (cp["leg"], cp["phase"], cp["outcome"]) == ("forward", "report", "completed"), cp
    assert cp["error"] == "Crash: summary hook died"
    assert _screen_state()["route"].startswith("#/runs/"), "the forward run summary is still on screen"

    _soak(abr2.launches, start="resume")
    state = _screen_state()
    assert state["launched"] == [f"{abr2.START_PROTOCOL} 10/13/26", f"{abr2.REVERSE_PROTOCOL} 10/13/26"], state
    assert agents.summaries == [abr2.START_PROTOCOL, abr2.REVERSE_PROTOCOL]
    assert agents.dashboard, "resume went back to the dashboard first"
    cp = checkpoint.load_checkpoint(IP)
    assert (cp["leg"], cp["phase"]) == ("reverse", "report"), cp


def test_stale_date_stops_the_driver_and_resume_relaunches_after_the_fix(url):
    _fresh(url, protocols=ABR2)
    checkpoint.checkpoint_path(IP).unlink(missing_ok=True)

    def stale(page):
        forward, reverse = abr2.launches(page)
        forward.date_added = "9/21/26"
        return forward, reverse

    agents = Agents(summary_raises={1: Crash("stop the test")}).install()
    try:
        asyncio.run(soak.soak(IP, stale))
    except LookupError:
        pass
    else:
        raise AssertionError("expected LookupError")
    cp = checkpoint.load_checkpoint(IP)
    assert (cp["leg"], cp["phase"]) == ("forward", "launch"), cp
    assert cp["error"].startswith("LookupError: no 'PCR Protocol with TC Auto Sealing Lid' row") and "10/13/26" in cp["error"]
    assert cp["step"].startswith("the 'PCR Protocol"), cp
    assert checkpoint.describe_resume(cp) == "return to the dashboard, then launch the forward protocol"

    _soak(abr2.launches, start="resume")
    assert _screen_state()["launched"] == [f"{abr2.START_PROTOCOL} 10/13/26"]
    assert agents.summaries == [abr2.START_PROTOCOL]


def test_resume_mid_run_waits_for_the_run_without_resetting(url):
    _fresh(url, protocols=ABR2, runMs=4000, outcome="failed")
    checkpoint.checkpoint_path(IP).unlink(missing_ok=True)
    agents = Agents(jira_raises={2: Crash("stop the test")}).install()
    asyncio.run(_launch(lambda page: abr2.launches(page)[1]))
    assert _screen_state()["route"].startswith("#/runs/")
    checkpoint.save(IP, leg="reverse", protocol=abr2.REVERSE_PROTOCOL, phase="run")
    agents.dashboard.clear()

    _soak(abr2.launches, start="resume")
    assert agents.jira == [IP, IP], "the failed reverse run, then the failed forward run, were ticketed"
    assert agents.dashboard, "the dashboard agent only ran after the outcome"
    state = _screen_state()
    assert state["launched"] == [f"{abr2.REVERSE_PROTOCOL} 10/13/26", f"{abr2.START_PROTOCOL} 10/13/26"], state


def main():
    server, chrome, url = _start_odd()
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_"):
                started = time.monotonic()
                fn(url)
                print(f"pass {name} ({time.monotonic() - started:.0f}s)", flush=True)
    finally:
        chrome.terminate()
        server.shutdown()
    print("ok")


if __name__ == "__main__":
    main()
