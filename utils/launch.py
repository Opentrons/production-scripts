from utils.page import protocol_row, tap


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

    async def run(self):
        # Playwright treats timeout=0 as no timeout. Launch controls can take an
        # unpredictable amount of time to appear while the robot is preparing.
        row = await protocol_row(
            self.page, self.protocol_name, self.date_added, timeout=0
        )
        await tap(self.page, row, timeout=0)
        await tap(self.page, "Start setup", timeout=0)
        for step in self.setup_steps:
            await tap(self.page, step() if callable(step) else step, timeout=0)
        if self.confirm_values:
            await tap(self.page, "Confirm values", timeout=0)
        if self.apply_offsets:
            offsets = self.page.get_by_text("Labware Offsets", exact=True)
            await offsets.wait_for(state="visible", timeout=0)
            await tap(self.page, offsets, timeout=0)
            await tap(self.page, "Apply offsets", timeout=0)
        play = self.page.get_by_role("button", name="play")
        await play.wait_for(state="visible", timeout=0)
        await tap(self.page, play, timeout=0)
        start_btn = self.page.get_by_role("button", name="Start run").first
        await start_btn.wait_for(state="visible", timeout=0)
        await tap(self.page, start_btn, timeout=0)
        if self.proceed_to_run:
            proceed = self.page.get_by_role("button", name="Proceed to run").first
            await proceed.wait_for(state="visible", timeout=0)
            await tap(self.page, proceed, timeout=0)