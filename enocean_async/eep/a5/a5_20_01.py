"""A5-20-01: Battery powered actuator (BI-DIR), HVAC valve.

The actuator reports its status (telegram 0) and takes a command (telegram 1) only right after
it has sent: the gateway answers each status telegram with the command it keeps for the device
(see ``EEPSpecification.answers_on_receipt``). Of the command, the valve position is supported;
the set point, the room temperature and the service bits are sent as 0.

Reference: EnOcean Equipment Profiles 2.6.8, A5-20-01. Eltako FKS-SV: Eltako, "FKS-SV EnOcean
EEP" (the bits as the valve uses them).
"""

from ...semantics.instructable import Instructable
from ...semantics.instructions.valve import SetValvePosition
from ...semantics.observable import Observable
from ...semantics.observers.scalar import scalar_factory
from ..id import EEP
from ..message import EEPMessageType, RawEEPMessage
from ..profile import EEPDataField, EEPSpecification, EEPTelegram, Entity

_STATUS = 0
_COMMAND = 1
_MAX_POSITION = 100

_STATUS_FIELDS = [
    # DB3: current valve position 0–100 %
    EEPDataField(
        id="CV",
        name="Current valve position",
        offset=0,
        size=8,
        range_min=0,
        range_max=100,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
        observable=Observable.VALVE_POSITION,
    ),
    # DB2: status flags (8 individual bits)
    EEPDataField(
        id="SO",
        name="Service On",
        offset=8,
        size=1,
        range_enum={0: "Off", 1: "On"},
    ),
    EEPDataField(
        id="ENIE",
        name="Energy input enabled",
        offset=9,
        size=1,
        range_enum={0: "False", 1: "True"},
    ),
    EEPDataField(
        id="ES",
        name="Energy storage charged",
        offset=10,
        size=1,
        range_enum={0: "False", 1: "True"},
    ),
    EEPDataField(
        id="BCAP",
        name="Battery capacity low (change soon)",
        offset=11,
        size=1,
        range_enum={0: "True", 1: "False"},
    ),
    EEPDataField(
        id="CCO",
        name="Contact cover open",
        offset=12,
        size=1,
        range_enum={0: "False", 1: "True"},
    ),
    EEPDataField(
        id="FTS",
        name="Failure temperature sensor out of range",
        offset=13,
        size=1,
        range_enum={0: "False", 1: "True"},
    ),
    EEPDataField(
        id="DWO",
        name="Detection, window open",
        offset=14,
        size=1,
        range_enum={0: "False", 1: "True"},
    ),
    EEPDataField(
        id="ACO",
        name="Actuator obstructed",
        offset=15,
        size=1,
        range_enum={0: "False", 1: "True"},
    ),
    # DB1: temperature 0–255 raw → 0–40 °C
    EEPDataField(
        id="TMP",
        name="Temperature",
        offset=16,
        size=8,
        range_min=0,
        range_max=255,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 40.0,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE,
    ),
    # DB0.3: LRN bit
    EEPDataField(
        id="LRNB",
        name="LRN Bit",
        offset=28,
        size=1,
        range_enum={0: "Teach-in telegram", 1: "Data telegram"},
    ),
]


def _bit(field_id: str, name: str, offset: int) -> EEPDataField:
    return EEPDataField(id=field_id, name=name, offset=offset, size=1)


_COMMAND_FIELDS = [
    # DB3: valve position 0–100 % (with SPS = 0)
    EEPDataField(
        id="SP",
        name="Valve position",
        offset=0,
        size=8,
        range_min=0,
        range_max=100,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
    ),
    # DB2: room temperature from the controller, inverted (0–255 = 40–0 °C; 0 is 40 °C, as an
    # FKS-SV showed in set point mode); the valve does not regulate in position mode (SPS = 0)
    # and is sent 0 then
    EEPDataField(id="TMP", name="Temperature from the controller", offset=8, size=8),
    # DB1: run init sequence, lift set, valve open, valve close, summer bit,
    # set point selection, set point inverse, select function
    _bit("RIN", "Run init sequence", 16),
    _bit("LFS", "Lift set", 17),
    _bit("VO", "Valve open / maintenance", 18),
    _bit("VC", "Valve closed", 19),
    _bit("SB", "Summer bit", 20),
    _bit("SPS", "Set point selection", 21),
    _bit("SPN", "Set point inverse", 22),
    _bit("RCU", "Select function", 23),
    # DB0.3: LRN bit
    EEPDataField(
        id="LRNB",
        name="LRN Bit",
        offset=28,
        size=1,
        range_enum={0: "Teach-in telegram", 1: "Data telegram"},
    ),
]


def _encode_set_valve_position(
    action: SetValvePosition, _config: dict
) -> RawEEPMessage:
    position = action.position
    if isinstance(position, bool) or not isinstance(position, int):
        raise ValueError(f"Valve position must be a whole number, not {position!r}")
    if not 0 <= position <= _MAX_POSITION:
        raise ValueError(f"Valve position {position} is outside 0 to {_MAX_POSITION} %")
    msg = RawEEPMessage(
        sender=None, message_type=EEPMessageType(id=_COMMAND, description="Command")
    )
    msg.raw["SP"] = position
    # set point selection 0: the value in DB3 is a valve position
    for field_id in ("TMP", "RIN", "LFS", "VO", "VC", "SB", "SPS", "SPN", "RCU"):
        msg.raw[field_id] = 0
    msg.raw["LRNB"] = 1
    return msg


EEP_A5_20_01 = EEPSpecification(
    eep=EEP("A5-20-01"),
    name="HVAC component – battery powered actuator (BI-DIR)",
    telegrams={
        _STATUS: EEPTelegram(name="Status", datafields=_STATUS_FIELDS),
        _COMMAND: EEPTelegram(name="Command", datafields=_COMMAND_FIELDS),
    },
    observers=[
        scalar_factory(Observable.VALVE_POSITION),
        scalar_factory(Observable.TEMPERATURE),
    ],
    encoders={Instructable.SET_VALVE_POSITION: _encode_set_valve_position},
    entities=[
        Entity(
            id="valve_position",
            observables=frozenset({Observable.VALVE_POSITION}),
            actions=frozenset({Instructable.SET_VALVE_POSITION}),
        ),
        Entity(id="temperature", observables=frozenset({Observable.TEMPERATURE})),
    ],
    uses_addressed_sending=False,
    answers_on_receipt=True,
)

__all__ = ["EEP_A5_20_01"]
