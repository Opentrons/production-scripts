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
        heater_shaker=False
    ):
        self.page = page
        self.protocol_name = protocol_name
        self.date_added = date_added
        self.confirm_values = confirm_values
        self.apply_offsets = apply_offsets
        self.proceed_to_run = proceed_to_run
        self.setup_steps = setup_steps or []
        
    async def run(self):
        row = await protocol_row(self.page, self.protocol_name, self.date_added)
        await tap(self.page, row)
        await tap(self.page, "Start setup")
        for step in self.setup_steps:
            await tap(self.page, step)
        if self.confirm_values:
            await tap(self.page, "Confirm values")
        if self.apply_offsets:
            offsets = self.page.get_by_text("Labware Offsets", exact=True)
            await offsets.wait_for(state="visible", timeout=300_000)
            await tap(self.page, offsets)
            await tap(self.page, "Apply offsets")
        play = self.page.get_by_role("button", name="play")
        await play.wait_for(state="visible", timeout=300_000)
        await tap(self.page, play)
        start_btn = self.page.get_by_role("button", name="Start run").first
        await start_btn.wait_for(state="visible", timeout=300_000)
        await tap(self.page, start_btn)
        if self.proceed_to_run:
            proceed = self.page.get_by_role("button", name="Proceed to run").first
            await proceed.wait_for(state="visible", timeout=300_000)
            await tap(self.page, proceed)