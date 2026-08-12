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
    "PARTIAL_TIP_RACK_1000": ["C2", "B3"],
    "SRC_RESERVOIR": "B1",
    "LABWARE": ["D2"],
}

def run(protocol: ProtocolContext):
    # add labware
    reservoir_12well = protocol.load_labware('opentrons_tough_12_reservoir_22ml', 'D2')
    tip_rack_partial_1 = protocol.load_labware(
        "opentrons_flex_96_tiprack_1000ul", str(SLOTS["PARTIAL_TIP_RACK_1000"][0])
    )

    src_reservoir = protocol.load_labware(
        "nest_1_reservoir_290ml", str(SLOTS["SRC_RESERVOIR"])
    )
    pipette = protocol.load_instrument("flex_96channel_1000", tip_racks=[tip_rack_partial_1])

    # add liquid to first column of 12 well reservoir
    pipette.configure_nozzle_layout(
        style=COLUMN,
        start="A1",
        tip_racks=[tip_rack_partial_1]
    )

    pipette.transfer(
        937,
        src_reservoir["A1"],
        reservoir_12well["A1"],
        trash=False,
        blow_out=False,
        blowout_location="destination well",
    )
