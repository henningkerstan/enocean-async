"""A5-11: Controller status.

A5-11-02: Temperature controller output. A room temperature controller reports its output, fan
stage, set point and modes; it takes no commands in this profile.

Reference: EnOcean Equipment Profiles (EEP), A5-11-02 (submitted by Thermokon).

The fan stage counts the same whether it was chosen by hand or by the controller; which of the
two, the automatic/override state (CST) and the energy hold-off (ERH) are only decoded.

A5-11-03: Blind status. A module for blinds, awnings or shutters reports its position, slat
angle, movement and errors in this telegram, as far as it knows them; it takes no commands in
this profile.

Reference: EnOcean Equipment Profiles (EEP), A5-11-03 (submitted by PEHA / infratec), with the
correction of EEP 2.6.5: the angle is 0…90 in 2° steps, 0…180°.

The position counts 0 % = open, unless the module reports its inverse mode (MOTP), in which it
counts 0 % = closed. A position and an angle count only if their flags (PVF, AVF) say that the
module knows them. The movement (ST) and the end position (EP) are two fields; this profile
combines them into one cover state.
"""

from ...semantics.observable import Observable
from ...semantics.types import DeviceConfig
from ..id import EEP
from ..message import DecodedValues, RawValues, ValueWithContext
from ..profile import EEPDataField, Entity, SimpleProfileSpecification
from ._slat_angle import END_ANGLE, START_ANGLE, angle_percent

_FAN_STAGES = {
    0: "0",
    1: "1",
    2: "2",
    3: "3",
    16: "0",
    17: "1",
    18: "2",
    19: "3",
}
"""Fan stage of each raw value of FAN: 0-3 set by hand, 16-19 by the controller."""


def _fan_stage(
    raw: RawValues, _decoded: DecodedValues, _config: DeviceConfig
) -> ValueWithContext | None:
    """Give the fan stage; none if it is not available (255) or the value is not defined."""
    stage = _FAN_STAGES.get(raw.get("FAN", -1))
    if stage is None:
        return None
    return ValueWithContext(name="Fan stage", value=stage, unit=None)


EEP_A5_11_02 = SimpleProfileSpecification(
    eep=EEP("A5-11-02"),
    name="Temperature controller output",
    datafields=[
        EEPDataField(
            id="CVAR",
            name="Control variable",
            offset=0,
            size=8,
            range_max=255,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 100.0,
            unit_fn=lambda _: "%",
            observable=Observable.OUTPUT_VALUE,
        ),
        EEPDataField(
            id="FAN",
            name="Fan stage",
            offset=8,
            size=8,
            range_enum={
                0: "Stage 0, manual",
                1: "Stage 1, manual",
                2: "Stage 2, manual",
                3: "Stage 3, manual",
                16: "Stage 0, automatic",
                17: "Stage 1, automatic",
                18: "Stage 2, automatic",
                19: "Stage 3, automatic",
                255: "Not available",
            },
        ),
        EEPDataField(
            id="ASP",
            name="Actual set point",
            offset=16,
            size=8,
            range_max=255,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 51.2,
            unit_fn=lambda _: "°C",
            observable=Observable.TEMPERATURE_SETPOINT,
        ),
        EEPDataField(
            id="ALR",
            name="Alarm",
            offset=24,
            size=1,
            range_enum={0: "No alarm", 1: "Alarm (internal error)"},
            observable=Observable.ERROR_LEVEL,
            true_values=frozenset({1}),
        ),
        EEPDataField(
            id="CTM",
            name="Controller mode",
            offset=25,
            size=2,
            # 0 is not defined and gives no value
            range_enum={1: "heat", 2: "cool", 3: "off"},
            observable=Observable.HVAC_MODE,
        ),
        EEPDataField(
            id="CST",
            name="Controller state",
            offset=27,
            size=1,
            range_enum={0: "Automatic", 1: "Override"},
        ),
        EEPDataField(
            id="LRNB",
            name="LRN bit",
            offset=28,
            size=1,
            range_enum={0: "Teach-in telegram", 1: "Data telegram"},
        ),
        EEPDataField(
            id="ERH",
            name="Energy hold-off",
            offset=29,
            size=1,
            range_enum={0: "Normal", 1: "Energy hold-off or dew point"},
        ),
        EEPDataField(
            id="RO",
            name="Room occupancy",
            offset=30,
            size=2,
            range_enum={
                0: "occupied",
                1: "unoccupied",
                2: "standby",
                3: "frost_protection",
            },
            observable=Observable.OCCUPANCY_MODE,
        ),
    ],
    computed_observables={Observable.FAN_STAGE: _fan_stage},
    entities=[
        Entity.for_observable(Observable.OUTPUT_VALUE),
        Entity(
            id=Observable.FAN_STAGE.value,
            observables=frozenset({Observable.FAN_STAGE}),
            possible_enum_values={
                Observable.FAN_STAGE: frozenset(_FAN_STAGES.values())
            },
        ),
        Entity.for_observable(Observable.TEMPERATURE_SETPOINT),
        Entity.for_observable(Observable.ERROR_LEVEL),
        Entity.for_observable(Observable.HVAC_MODE),
        Entity.for_observable(Observable.OCCUPANCY_MODE),
    ],
)


def _position(
    raw: RawValues, _decoded: DecodedValues, _config: DeviceConfig
) -> ValueWithContext | None:
    """Give the position with 100 % = open, as ``Observable.POSITION`` counts.

    The profile counts 0 % = open, or 0 % = closed in the inverse mode (MOTP = 1). Without the
    position flag (PVF) the module knows no position.
    """
    if raw.get("PVF") != 1:
        return None
    bsp = raw.get("BSP")
    if bsp is None or bsp > 100:
        return None
    return ValueWithContext(
        name="Position", value=bsp if raw.get("MOTP") == 1 else 100 - bsp, unit="%"
    )


def _angle(
    raw: RawValues, _decoded: DecodedValues, config: DeviceConfig
) -> ValueWithContext | None:
    """Give the slat angle in percent, scaled from ``start_angle`` to ``end_angle``.

    Without the angle flag (AVF) the module knows no angle. An angle beyond 180° gives none, and
    so does one outside ``start_angle``…``end_angle``: with the default range of 0°…90°, a
    negative angle gives no value, so a blind that reports negative angles needs
    ``start_angle`` below 0°. The profile does not say which direction is negative.
    """
    if raw.get("AVF") != 1:
        return None
    steps = raw.get("AN")
    if steps is None or steps > 90:
        return None
    angle = angle_percent(steps * 2 * (-1 if raw.get("AS") == 1 else 1), config)
    if angle is None:
        return None
    return ValueWithContext(name="Angle", value=angle, unit="%")


_MOVEMENTS = {1: "stopped", 2: "opening", 3: "closing"}
_END_POSITIONS = {2: "open", 3: "closed"}


def _cover_state(
    raw: RawValues, _decoded: DecodedValues, _config: DeviceConfig
) -> ValueWithContext | None:
    """Give the state of the blind: moving, else at an end position, else stopped.

    A blind that moves has left its end position, so the movement counts first. Neither a
    status nor an end position gives none.
    """
    status = raw.get("ST")
    end_position = _END_POSITIONS.get(raw.get("EP", 0))
    if status in (2, 3):
        state = _MOVEMENTS[status]
    elif end_position is not None:
        state = end_position
    elif status == 1:
        state = "stopped"
    else:
        return None
    return ValueWithContext(name="Cover state", value=state, unit=None)


EEP_A5_11_03 = SimpleProfileSpecification(
    eep=EEP("A5-11-03"),
    name="Blind status",
    datafields=[
        EEPDataField(
            id="BSP",
            name="Blind/shutter position",
            offset=0,
            size=8,
            range_max=100,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 100.0,
            unit_fn=lambda _: "%",
        ),
        EEPDataField(
            id="AS",
            name="Angle sign",
            offset=8,
            size=1,
            range_enum={0: "Positive sign", 1: "Negative sign"},
        ),
        EEPDataField(
            id="AN",
            name="Angle",
            offset=9,
            size=7,
            range_max=90,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 180.0,
            unit_fn=lambda _: "°",
        ),
        EEPDataField(
            id="PVF",
            name="Position value flag",
            offset=16,
            size=1,
            range_enum={
                0: "No position value available",
                1: "Position value available",
            },
        ),
        EEPDataField(
            id="AVF",
            name="Angle value flag",
            offset=17,
            size=1,
            range_enum={0: "No angle value available", 1: "Angle value available"},
        ),
        EEPDataField(
            id="ES",
            name="Error state",
            offset=18,
            size=2,
            # 3 is not used and gives no value
            range_enum={
                0: "No error present",
                1: "End-positions are not configured",
                2: "Internal failure",
            },
            observable=Observable.ERROR_LEVEL,
            true_values=frozenset({1, 2}),
        ),
        EEPDataField(
            id="EP",
            name="End-position",
            offset=20,
            size=2,
            range_enum={
                0: "No end-position available",
                1: "No end-position reached",
                2: "Blind fully open",
                3: "Blind fully closed",
            },
        ),
        EEPDataField(
            id="ST",
            name="Status",
            offset=22,
            size=2,
            range_enum={
                0: "No status available",
                1: "Blind is stopped",
                2: "Blind opens",
                3: "Blind closes",
            },
        ),
        EEPDataField(
            id="SM",
            name="Service mode",
            offset=24,
            size=1,
            range_enum={0: "Normal mode", 1: "Service mode"},
        ),
        EEPDataField(
            id="MOTP",
            name="Mode of the position",
            offset=25,
            size=1,
            range_enum={0: "0 % = open", 1: "0 % = closed (inverse)"},
        ),
        EEPDataField(
            id="LRNB",
            name="LRN bit",
            offset=28,
            size=1,
            range_enum={0: "Teach-in telegram", 1: "Data telegram"},
        ),
    ],
    computed_observables={
        Observable.POSITION: _position,
        Observable.ANGLE: _angle,
        Observable.COVER_STATE: _cover_state,
    },
    entities=[
        Entity.for_observable(Observable.POSITION),
        Entity.for_observable(Observable.ANGLE),
        Entity.for_observable(Observable.COVER_STATE),
        Entity.for_observable(Observable.ERROR_LEVEL),
        START_ANGLE,
        END_ANGLE,
    ],
)
