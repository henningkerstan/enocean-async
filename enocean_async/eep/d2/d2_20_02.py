"""D2-20-02: Fan control, type 0x02."""

from ...semantics.action import Action
from ...semantics.instructions.fan import SetFanSpeed
from ...semantics.observable import Observable
from ...semantics.types import DeviceConfig
from ..id import EEP
from ..message import (
    DecodedValues,
    EEPMessageType,
    RawEEPMessage,
    RawValues,
    ValueWithContext,
)
from ..profile import EEPDataField, EEPSpecification, EEPTelegram, Entity


def _fan_speed(
    raw: RawValues, decoded: DecodedValues, _config: DeviceConfig
) -> ValueWithContext | None:
    """Return a numeric fan-speed value (0–100 %) from the fan status telegram.

    Raw values above 100 are ignored (return None → no Observation emitted): in a
    status message 101–254 are reserved and 255 means "not supported", in a control
    message 253–255 mean Auto, Default and No change.
    """
    fs = raw.get("FS")
    if fs is None or fs > 100:
        return None
    return ValueWithContext(name="Fan speed", value=fs, unit="%")


def _encode_set_fan_speed(instruction: SetFanSpeed) -> RawEEPMessage:
    msg = RawEEPMessage(
        sender=None,
        message_type=EEPMessageType(id=0, description="Fan control message"),
    )
    msg.raw["FS"] = instruction.fan_speed
    msg.raw["RSR"] = instruction.room_size_reference
    msg.raw["RS"] = instruction.room_size
    return msg


EEP_D2_20_02 = EEPSpecification(
    eep=EEP("D2-20-02"),
    name="Fan control, type 0x02",
    # the message type is bit 7 alone: bits 0...6 are reserved
    cmd_size=1,
    cmd_offset=7,
    telegrams={
        0: EEPTelegram(
            name="Fan control message",
            datafields=[
                EEPDataField(
                    id="CMD",
                    name="Command",
                    offset=7,
                    size=1,
                    range_enum={0: "Fan control message"},
                ),
                EEPDataField(
                    id="RSR",
                    name="Room size reference",
                    offset=10,
                    size=2,
                    range_enum={
                        0: "Used",
                        1: "Not used",
                        2: "Default",
                        3: "No change",
                    },
                ),
                EEPDataField(
                    id="RS",
                    name="Room size",
                    offset=12,
                    size=4,
                    range_enum={
                        0: "< 25m²",
                        1: "25m² - 50m²",
                        2: "50m² - 75m²",
                        3: "75m² - 100m²",
                        4: "100m² - 125m²",
                        5: "125m² - 150m²",
                        6: "150m² - 175m²",
                        7: "175m² - 200m²",
                        8: "200m² - 225m²",
                        9: "225m² - 250m²",
                        10: "250m² - 275m²",
                        11: "275m² - 300m²",
                        12: "300m² - 325m²",
                        13: "325m² - 350m²",
                        14: ">350m²",
                        15: "No change",
                    },
                ),
                EEPDataField(
                    id="FS",
                    name="Fan speed",
                    offset=24,
                    size=8,
                    range_enum={
                        **{i: f"{i}%" for i in range(101)},
                        **{i: "Reserved" for i in range(101, 253)},
                        253: "Auto",
                        254: "Default",
                        255: "No change",
                    },
                ),
            ],
        ),
        1: EEPTelegram(
            name="Fan status message",
            datafields=[
                EEPDataField(
                    id="CMD",
                    name="Command",
                    offset=7,
                    size=1,
                    range_enum={1: "Fan status message"},
                ),
                EEPDataField(
                    id="HCS",
                    name="Humidity control status",
                    offset=8,
                    size=2,
                    range_enum={
                        0: "Disabled",
                        1: "Enabled",
                        2: "Reserved",
                        3: "Not supported",
                    },
                ),
                EEPDataField(
                    id="RSR",
                    name="Room size reference",
                    offset=10,
                    size=2,
                    range_enum={
                        0: "Used",
                        1: "Not used",
                        2: "Reserved",
                        3: "Not supported",
                    },
                ),
                EEPDataField(
                    id="RS",
                    name="Room size",
                    offset=12,
                    size=4,
                    range_enum={
                        0: "< 25m²",
                        1: "25m² - 50m²",
                        2: "50m² - 75m²",
                        3: "75m² - 100m²",
                        4: "100m² - 125m²",
                        5: "125m² - 150m²",
                        6: "150m² - 175m²",
                        7: "175m² - 200m²",
                        8: "200m² - 225m²",
                        9: "225m² - 250m²",
                        10: "250m² - 275m²",
                        11: "275m² - 300m²",
                        12: "300m² - 325m²",
                        13: "325m² - 350m²",
                        14: ">350m²",
                        15: "Not supported",
                    },
                ),
                EEPDataField(
                    id="FS",
                    name="Fan speed",
                    offset=24,
                    size=8,
                    range_enum={
                        **{i: f"{i}%" for i in range(101)},
                        **{i: "Reserved" for i in range(101, 255)},
                        255: "Not supported",
                    },
                ),
            ],
        ),
    },
    encoders={
        Action.SET_FAN_SPEED: lambda i, _: _encode_set_fan_speed(i),
    },
    computed_observables={Observable.FAN_SPEED: _fan_speed},
    entities=[
        Entity(
            id="fan",
            observables=frozenset({Observable.FAN_SPEED}),
            actions=frozenset({Action.SET_FAN_SPEED}),
        )
    ],
)
