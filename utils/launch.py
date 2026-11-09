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
        """(label, target) in tap order. A target is text, or a callable returning a locator."""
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
            steps += [("Labware Offsets", "Labware Offsets"), ("Apply offsets", "Apply offsets")]
        steps += [
            ("the play button", lambda: page.get_by_role("button", name="play")),
            ("Start run", lambda: page.get_by_role("button", name="Start run").first),
        ]
        if self.proceed_to_run:
            steps.append(("Proceed to run", lambda: page.get_by_role("button", name="Proceed to run").first))
        return steps

    async def run(self):
        for label, target in self.steps():
            self.step = label
            if target is None:
                await self._create_run()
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

    async def _tap(self, label, target):
        for attempt in range(SCREEN_AGENTS_PER_STEP + 1):
            try:
                found = target() if callable(target) else target
                if inspect.isawaitable(found):
                    found = await found
                await tap(self.page, found, timeout=STEP_TIMEOUT_S * 1000)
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
