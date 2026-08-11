"""
Opentrons Flex protocol skeleton.

Copy this file and fill in the specifics. Everything in ALL_CAPS_ANGLE_BRACKETS or
marked TODO is a placeholder. Confirm every labware / pipette / module string and
the apiLevel against the allow-list / installed opentrons package before running —
the strings below are patterns, not guaranteed-current identifiers.

Docs: /workspace/knowledge/python-api/docs/index.md
Step groups: /workspace/knowledge/python-api/docs/groups.md
Cheatsheet: /workspace/knowledge/python-api/cheatsheet.md

Deck layout (edit to match this protocol):
#        1            2             3               4 (staging)
#   A: [ module ]   plate         tip_rack         (reserve)
#   B: [ module ]   reservoir     tip_rack         (reserve)
#   C: temp_mod     tip_rack      tip_rack         (labware)
#   D: mag_block    tip_rack      [waste/trash]    (reserve)
"""

from opentrons import protocol_api
from opentrons import types
import math
import numpy as np

metadata = {
    "protocolName": "<DESCRIPTIVE NAME>",
    "author": "<AUTHOR>",
    "description": "<WHAT THIS PROTOCOL DOES>",
}

requirements = {
    "robotType": "Flex",
    "apiLevel": "2.29",  # TODO: use the pinned apiLevel from the request; do not invent
}


def add_parameters(parameters: protocol_api.Parameters):
    """Runtime parameters -> controls in the Opentrons App.

    Opentrons hard limits (Analysis will reject longer strings):
      display_name  <= 30 characters
      description   <= 100 characters
    Put long behavioral checklists in run() / comments, not in description.
    """
    parameters.add_str(
        variable_name="SAMPLES",
        display_name="Number of Samples",  # <= 30 chars
        default="24x",
        choices=[
            {"display_name": "8 Samples (1 column)", "value": "8x"},
            {"display_name": "16 Samples (2 columns)", "value": "16x"},
            {"display_name": "24 Samples (3 columns)", "value": "24x"},
        ],
    )
    parameters.add_bool(
        variable_name="DRYRUN",
        display_name="Dry Run",
        description="When on, skip delays/thermocycling and return tips.",
        default=False,
    )


def run(protocol: protocol_api.ProtocolContext):
    # ---- 1. Parameters ----
    NUM_COL = int(protocol.params.SAMPLES.replace("x", "")) // 8
    DRYRUN = protocol.params.DRYRUN
    settling_time = 2 if not DRYRUN else 0.25  # single tunable settling variable

    # ---- 2. Trash / waste ----
    # waste_chute = protocol.load_waste_chute()   # NOTE: occupies D3 -> no labware in D3
    # trash = protocol.load_trash_bin("A3")       # alternative: trash bin

    # ---- 3. Modules (guard optional modules with booleans) ----
    # thermocycler = protocol.load_module("thermocyclerModuleV2")  # spans A1+B1
    # mag_block = protocol.load_module("magneticBlockV1", "D1")
    # temp_mod = protocol.load_module("temperature module gen2", "C1")

    # ---- 4. Labware ----
    # sample_plate = protocol.load_labware(
    #     "opentrons_96_wellplate_200ul_pcr_full_skirt", "A2"
    # )

    # ---- 5. Pipettes ----
    # pipette = protocol.load_instrument(
    #     "flex_1channel_1000", "left", tip_racks=[...]
    # )

    # ---- 6. Liquid loading guide ----
    # beads = protocol.define_liquid(
    #     name="AMPure Beads",
    #     description="Vortex before loading",
    #     display_color="#795548",
    # )
    # reservoir["A1"].load_liquid(beads, volume=10000)

    # ============================================================
    # 7. SAFETY INTERLOCKS (required in every protocol)
    # ============================================================
    waste_vol = 0

    def _waste_track(vol, tips_per_col=8):
        nonlocal waste_vol
        waste_vol += vol * tips_per_col
        if waste_vol >= 180000:  # 180 mL: 15 mL margin under NEST 195 mL
            blink()
            protocol.pause("Please empty liquid waste before resuming.")
            waste_vol = 0

    drop_count = 0

    def _tip_drop_track(tips=8):
        nonlocal drop_count
        drop_count += tips
        if drop_count >= 150:  # conservative Flex trash-bin limit
            drop_count = 0
            blink()
            protocol.pause("Please empty the waste bin of all tips before continuing.")

    def blink():
        for _ in range(3):
            protocol.set_rail_lights(True)
            protocol.delay(minutes=0.01667)  # ~1 s
            protocol.set_rail_lights(False)
            protocol.delay(minutes=0.01667)

    def countdown(minutes, msg_prefix="Incubating"):
        """Delay with a live countdown on the App screen."""
        if minutes <= 0:
            return
        for t in np.arange(minutes, 0, -0.5):
            protocol.delay(
                minutes=min(0.5, float(t)),
                msg=f"{msg_prefix}: {t} minutes left.",
            )

    # ============================================================
    # 8. PROTOCOL STEPS (wrap each phase in group_steps)
    # Docs: /workspace/knowledge/python-api/docs/groups.md
    # ============================================================
    with protocol.group_steps(
        name="Setup complete",
        description="Placeholder — replace with the first real phase",
    ):
        # TODO: implement. Use the technique skills for patterns.
        pass

    # Example additional phases:
    # with protocol.group_steps(name="Transfer reagents", description="..."):
    #     ...
    # with protocol.group_steps(name="Incubate", description="..."):
    #     countdown(settling_time)

    # ============================================================
    # 9. DEACTIVATE MODULES
    # ============================================================
    # thermocycler.deactivate_block(); thermocycler.deactivate_lid()
    # temp_mod.deactivate()
    # h_s.deactivate_heater()
