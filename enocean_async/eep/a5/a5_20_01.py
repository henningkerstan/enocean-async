"""A5-20-01: Battery powered actuator (BI-DIR), HVAC valve.

The actuator reports its status (telegram 0) and takes a command (telegram 1) only right after
it has sent: the gateway answers each status telegram with the command it keeps for the device
(see ``EEPSpecification.listens_only_after_sending``). The command sets either a valve position (set
point selection 0: the controller regulates) or a temperature set point together with the room
temperature (set point selection 1: the actuator regulates itself); both may set the summer bit
and the inverted set point. A service command puts the actuator into service mode, with a run to
the mounting position, to 0 %, or its initialisation. Lift set (LFS) is not used.

Reference: EnOcean Equipment Profiles 2.6.8, A5-20-01. Eltako FKS-SV: Eltako, "FKS-SV EnOcean
EEP" (the bits as the valve uses them). The room temperature in DB2 is inverted (0 = 40 °C): an
FKS-SV with a set point of 30 °C closed with DB2 = 0, opened with 15 °C and closed with 35 °C.
The same valve took answers sent up to about 0.5 s after its telegram, not those sent after 1 s;
in service mode it went to the position in DB3, unless VO (mounting position) or VC (0 %) was set.
"""

from ...semantics.action import Action
from ...semantics.instructions.valve import (
    SetValvePosition,
    SetValveService,
    SetValveSetpoint,
)
from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..message import EEPMessageType, RawEEPMessage
from ..profile import EEPDataField, EEPSpecification, EEPTelegram, Entity

_STATUS = 0
_COMMAND = 1
_MAX_TEMPERATURE = 40.0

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
    # DB3: valve position 0–100 % (SPS = 0) or set point 0–255 = 0–40 °C (SPS = 1)
    EEPDataField(id="SP", name="Valve position or set point", offset=0, size=8),
    # DB2: room temperature from the controller, inverted: 0–255 = 40–0 °C; the valve does not
    # regulate in position mode (SPS = 0) and is sent 0 then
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


# the instructions check their values (position 0–100 %, temperatures 0–40 °C, the flags)
def _encode_set_valve_position(
    instruction: SetValvePosition, _config: dict
) -> RawEEPMessage:
    # set point selection 0: the value in DB3 is a valve position
    return _command(
        instruction.position, room=0, bits={"SPS": 0, **_options(instruction)}
    )


def _encode_set_valve_setpoint(
    instruction: SetValveSetpoint, _config: dict
) -> RawEEPMessage:
    # set point selection 1: DB3 is a set point; DB2 the room temperature, inverted
    return _command(
        round(instruction.setpoint / _MAX_TEMPERATURE * 255),
        room=255 - round(instruction.room_temperature / _MAX_TEMPERATURE * 255),
        bits={"SPS": 1, **_options(instruction)},
    )


def _encode_set_valve_service(
    instruction: SetValveService, _config: dict
) -> RawEEPMessage:
    bits = {
        "RCU": 1,
        "VO": int(instruction.mounting_position),
        "VC": int(instruction.close),
        "RIN": int(instruction.run_init),
    }
    # in service mode the actuator goes to the position in DB3, unless VO or VC is set
    return _command(instruction.position, room=0, bits=bits)


def _options(instruction: SetValvePosition | SetValveSetpoint) -> dict[str, int]:
    return {"SB": int(instruction.summer_mode), "SPN": int(instruction.inverted)}


def _command(sp: int, room: int, bits: dict[str, int]) -> RawEEPMessage:
    msg = RawEEPMessage(
        sender=None, message_type=EEPMessageType(id=_COMMAND, description="Command")
    )
    msg.raw["SP"] = sp
    msg.raw["TMP"] = room
    for field_id in ("RIN", "LFS", "VO", "VC", "SB", "SPS", "SPN", "RCU"):
        msg.raw[field_id] = bits.get(field_id, 0)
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
        pass_through_factory(Observable.VALVE_POSITION, entity_id="valve"),
        pass_through_factory(Observable.TEMPERATURE),
    ],
    encoders={
        Action.SET_VALVE_POSITION: _encode_set_valve_position,
        Action.SET_VALVE_SETPOINT: _encode_set_valve_setpoint,
        Action.SET_VALVE_SERVICE: _encode_set_valve_service,
    },
    entities=[
        Entity(
            id="valve",
            observables=frozenset({Observable.VALVE_POSITION}),
            actions=frozenset({Action.SET_VALVE_POSITION}),
        ),
        Entity(id="temperature", observables=frozenset({Observable.TEMPERATURE})),
        # the actuator regulates the room itself against the room temperature it is sent;
        # "temperature" is the actuator's own sensor, near the radiator
        Entity(id="climate", actions=frozenset({Action.SET_VALVE_SETPOINT})),
        # service runs: mounting position, close, initialisation
        Entity(id="valve_service", actions=frozenset({Action.SET_VALVE_SERVICE})),
    ],
    uses_addressed_sending=False,
    listens_only_after_sending=True,
)

__all__ = ["EEP_A5_20_01"]
