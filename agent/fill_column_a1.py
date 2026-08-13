from opentrons.protocol_api import (
    ProtocolContext,
    COLUMN,
)

metadata = {
    "protocolName": "ABR14 fill column A1",
    "author": "Raghav Mehta <raghav.mehta@opentrons.com>",
    "source": "Protocol Library",
}
requirements = {
    "robotType": "Flex",
    "apiLevel": "2.28",
}


SLOTS = {
    "TIP_RACK_1000": "A1",
    "SPARE_TIP_RACK_1000": "D2",
    "SRC_RESERVOIR": "B1",
    "DEST_RESERVOIR": "C1",
}

def run(protocol: ProtocolContext):
    # add labware
    reservoir_12well = protocol.load_labware(
        'opentrons_tough_12_reservoir_22ml',
        SLOTS["DEST_RESERVOIR"],
    )
    tip_rack_partial_1 = protocol.load_labware(
        "opentrons_flex_96_tiprack_1000ul",
        SLOTS["TIP_RACK_1000"],
    )
    spare_tip_rack_1000 = protocol.load_labware(
        "opentrons_flex_96_tiprack_1000ul",
        SLOTS["SPARE_TIP_RACK_1000"],
    )

    src_reservoir = protocol.load_labware(
        "nest_1_reservoir_290ml",
        SLOTS["SRC_RESERVOIR"],
    )
    pipette = protocol.load_instrument(
        "flex_96channel_1000",
        tip_racks=[tip_rack_partial_1, spare_tip_rack_1000],
    )

    # add liquid to first column of 12 well reservoir
    pipette.configure_nozzle_layout(
        style=COLUMN,
        start="A1",
        tip_racks=[tip_rack_partial_1, spare_tip_rack_1000],
    )

    pipette.transfer(
        937,
        src_reservoir["A1"],
        reservoir_12well["A1"],
        trash=False,
        blow_out=False,
        blowout_location="destination well",
    )
