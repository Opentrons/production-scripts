import inspect
import os

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from utils.page import protocol_row, send_screen_agent, tap

# Launch controls can take minutes to appear while the robot prepares. After this long a
# screen agent is sent to make the control visible, then the step is tried again.
STEP_TIMEOUT_S = float(os.environ.get("ABR_STEP_TIMEOUT_S", 600))
SCREEN_AGENTS_PER_STEP = 2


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
        self.step = None  # label of the step in progress, for the driver checkpoint

    def steps(self):
        """(label, target) in tap order. A target is text, or a callable returning a locator."""
        page, ms = self.page, STEP_TIMEOUT_S * 1000
        steps = [
            (
                f"the {self.protocol_name!r} row with Date Added {self.date_added!r}",
                lambda: protocol_row(page, self.protocol_name, self.date_added, timeout=ms),
            ),
            ("Start setup", "Start setup"),
        ]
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
            await self._tap(label, target)
        self.step = None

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
