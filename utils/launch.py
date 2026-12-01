import asyncio
import inspect
import json
import os
import re

import requests
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from utils.page import goto_route, protocol_row, send_screen_agent, tap

# Launch controls can take minutes to appear while the robot prepares. After this long a
# screen agent is sent to make the control visible, then the step is tried again.
STEP_TIMEOUT_S = float(os.environ.get("ABR_STEP_TIMEOUT_S", 600))
SCREEN_AGENTS_PER_STEP = 2
# {protocol name: {variableName: value}} from an automation. A protocol named here is started
# over the robot's HTTP API with these values instead of through the Start setup screens.
RTP = json.loads(os.environ.get("ABR_RTP") or "{}")
CREATE_RUN = "the run with the automation's parameter values"
_PROTOCOL_ROUTE = re.compile(r"#/protocols/([0-9a-fA-F-]{36})")
# "Labware Offsets" before 10.2, "Labware offsets" from 10.2.
_OFFSETS_ROW = re.compile(r"^Labware offsets$", re.IGNORECASE)


def create_run(robot_ip, protocol_id, values) -> str:
    """A run of protocol_id with these runtime parameter values. CSV parameters keep the file the
    protocol was last analyzed with, which is the one its last run used."""
    base, headers = f"http://{robot_ip}:31950", {"opentrons-version": "*"}
    protocol = requests.get(f"{base}/protocols/{protocol_id}", headers=headers, timeout=10).json()["data"]
    files = {}
    if protocol.get("analysisSummaries"):
        analysis_id = protocol["analysisSummaries"][-1]["id"]
        analysis = requests.get(f"{base}/protocols/{protocol_id}/analyses/{analysis_id}", headers=headers, timeout=10).json()["data"]
        files = {
            param["variableName"]: param["file"]["id"]
            for param in analysis.get("runTimeParameters") or []
            if param.get("type") == "csv_file" and (param.get("file") or {}).get("id")
        }
    body = {"data": {"protocolId": protocol_id, "runTimeParameterValues": values, "runTimeParameterFiles": files}}
    response = requests.post(f"{base}/runs", json=body, headers=headers, timeout=60)
    if not response.ok:
        raise StepError(f"{robot_ip} refused a run with {values}: {response.status_code} {response.text[:500]}")
    return response.json()["data"]["id"]


class StepError(RuntimeError):
    """A launch control never appeared, even after screen agents."""


class _Act:
    """A launch step that is more than one tap: the Launch method doing it."""

    def __init__(self, method):
        self.method = method


class Launch:
    def __init__(
        self,
        page,
        protocol_name,
        date_added,
        *,
        confirm_values=True,
        apply_offsets=True,
        proceed_to_run=True,
        setup_steps=None,
    ):
        self.page = page
        self.protocol_name = protocol_name
        self.date_added = date_added
        self.confirm_values = confirm_values
        self.apply_offsets = apply_offsets
        self.proceed_to_run = proceed_to_run
        self.setup_steps = setup_steps or []
        self.rtp = RTP.get(protocol_name) or {}
        self.step = None  # label of the step in progress, for the driver checkpoint

    def steps(self):
        """(label, target) in tap order. A target is text, a callable returning a locator, an _Act
        for a step that is more than one tap, or None to create the run over HTTP."""
        page, ms = self.page, STEP_TIMEOUT_S * 1000
        steps = [
            (
                f"the {self.protocol_name!r} row with Date Added {self.date_added!r}",
                lambda: protocol_row(page, self.protocol_name, self.date_added, timeout=ms),
            ),
        ]
        if self.rtp:
            # The parameter screens (and the CSV picker in setup_steps) are replaced by the run.
            steps.append((CREATE_RUN, None))
        else:
            steps.append(("Start setup", "Start setup"))
            steps += [(s if isinstance(s, str) else f"setup step {n}", s) for n, s in enumerate(self.setup_steps, 1)]
            if self.confirm_values:
                steps.append(("Confirm values", "Confirm values"))
        if self.apply_offsets:
            steps += [
                ("Labware offsets", lambda: page.get_by_text(_OFFSETS_ROW).first),
                ("Apply offsets", _Act(self._apply_offsets)),
            ]
        steps += [
            ("the play button", lambda: page.get_by_role("button", name="play")),
            ("Start run", lambda: page.get_by_role("button", name="Start run").first),
        ]
        if self.proceed_to_run:
            steps.append(("Proceed to run", _Act(self._proceed_to_run)))
        return steps

    async def run(self):
        for label, target in self.steps():
            self.step = label
            print(f"launching {self.protocol_name!r}: {label}", flush=True)
            if target is None:
                await self._create_run()
            elif isinstance(target, _Act):
                await self._retry(label, target.method)
            else:
                await self._tap(label, target)
        self.step = None

    async def _create_run(self):
        """On the protocol's page after its row was tapped: create the run, then open its setup."""
        route = str(await self.page.evaluate("() => window.location.hash"))
        found = _PROTOCOL_ROUTE.search(route)
        if not found:
            raise StepError(f"expected the {self.protocol_name!r} page after tapping its row, but the route is {route}")
        run_id = await asyncio.to_thread(create_run, self.page.robot_ip, found.group(1), self.rtp)
        print(f"created run {run_id} of {self.protocol_name!r} with {self.rtp}", flush=True)
        await goto_route(self.page, f"#/runs/{run_id}/setup")

    async def _apply_offsets(self):
        """Tap Apply offsets. From 10.2 the robot applies them itself and the screen says
        "Offsets applied" instead, so go back to the setup list."""
        page, ms = self.page, STEP_TIMEOUT_S * 1000
        apply = page.get_by_text("Apply offsets", exact=True).first
        applied = page.get_by_text("Offsets applied", exact=True).first
        await apply.or_(applied).first.wait_for(state="visible", timeout=ms)
        if await apply.is_visible():
            await tap(page, apply, timeout=ms)
        else:
            await tap(page, page.get_by_role("button").first, timeout=ms)

    async def _proceed_to_run(self):
        """Tap Proceed to run. A protocol without that step (ABR6's Olink on 10.2) goes from Start run
        straight to the run screen, whose pause button means the run is going."""
        page, ms = self.page, STEP_TIMEOUT_S * 1000
        proceed = page.get_by_role("button", name="Proceed to run").first
        await proceed.or_(page.get_by_role("button", name="pause")).first.wait_for(state="visible", timeout=ms)
        if await proceed.is_visible():
            await tap(page, proceed, timeout=ms)

    async def _tap(self, label, target):
        async def once():
            found = target() if callable(target) else target
            if inspect.isawaitable(found):
                found = await found
            await tap(self.page, found, timeout=STEP_TIMEOUT_S * 1000)

        await self._retry(label, once)

    async def _retry(self, label, step):
        for attempt in range(SCREEN_AGENTS_PER_STEP + 1):
            try:
                await step()
                return
            except PlaywrightTimeoutError:
                if attempt == SCREEN_AGENTS_PER_STEP:
                    raise StepError(
                        f"{label} did not appear while launching {self.protocol_name!r}, "
                        f"after {attempt} screen agents"
                    ) from None
            await send_screen_agent(
                self.page,
                f"The soak driver is launching protocol {self.protocol_name!r} and has waited "
                f"{STEP_TIMEOUT_S / 60:.0f} min for {label} to be visible so it can tap it. "
                f"Make {label} visible, then stop. Do not tap {label} itself.",
            )
