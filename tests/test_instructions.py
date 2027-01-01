"""Every instruction checks its values against their documented ranges when it is created."""

import pytest

from enocean_async import (
    EEP,
    EEP_SPECIFICATIONS,
    ActuatorDimMode,
    CoverAlarmAction,
    CoverLockMode,
    CoverRepositioningMode,
    FanRoomSizeReference,
)
from enocean_async.semantics.instructions import (
    CentralDim,
    CentralSwitch,
    QueryActuatorMeasurement,
    SetActuatorOutput,
    SetCoverParameters,
    SetCoverPositionAndAngle,
    SetFanSpeed,
    SetValvePosition,
    SetValveService,
    SetValveSetpoint,
)

# the values each instruction needs besides the one tested
BASE = {
    CentralSwitch: {"switch_on": True},
    CentralDim: {"dim_value": 50},
    SetCoverPositionAndAngle: {},
    SetCoverParameters: {},
    SetFanSpeed: {"fan_speed": 50},
    SetActuatorOutput: {"output_value": 50},
    QueryActuatorMeasurement: {},
    SetValvePosition: {"position": 50},
    SetValveSetpoint: {"setpoint": 21, "room_temperature": 20},
    SetValveService: {"position": 50},
}

VALID = [
    (CentralSwitch, "time", [0, 0.1, 5, 6553.5]),
    (CentralSwitch, "lock", [True, False]),
    (CentralDim, "dim_value", [0, 37.5, 100]),
    (CentralDim, "ramp_time", [None, 0, 255]),
    (CentralDim, "use_relative", [None, True, False]),
    (CentralDim, "store", [None, True]),
    (SetCoverPositionAndAngle, "position", [None, 0, 100]),
    (SetCoverPositionAndAngle, "angle", [None, 0, 100]),
    (SetCoverPositionAndAngle, "repositioning_mode", [0, 2]),
    (SetCoverPositionAndAngle, "lock_mode", [0, 2, 7]),
    (SetCoverParameters, "vertical_run_time", [None, 5, 32.5, 300]),
    (SetCoverParameters, "rotation_time", [None, 0, 0.01, 2.54]),
    (SetCoverParameters, "alarm_action", [0, 3, 7]),
    (SetFanSpeed, "fan_speed", [0, 100, 253, 255]),
    (SetFanSpeed, "room_size_reference", [0, 3]),
    (SetFanSpeed, "room_size", [0, 15]),
    (SetActuatorOutput, "output_value", [0, 100, 127]),
    (SetActuatorOutput, "dim_mode", [0, 4]),
    (QueryActuatorMeasurement, "query_power", [True, False]),
    (SetValvePosition, "position", [0, 100]),
    (SetValveSetpoint, "setpoint", [0, 21.5, 40]),
    (SetValveService, "position", [0, 100]),
]

INVALID = [
    (CentralSwitch, "time", [-1, 0.05, 6553.6, True, None]),
    (CentralSwitch, "switch_on", [1, None]),
    (CentralSwitch, "delay", ["no"]),
    (CentralDim, "dim_value", [-0.1, 100.1, float("nan"), True, None]),
    (CentralDim, "ramp_time", [-1, 256, 2.5]),
    (CentralDim, "use_relative", [1]),
    (CentralDim, "switch_on", [None]),
    (SetCoverPositionAndAngle, "position", [-5, 101, 50.5, True]),
    (SetCoverPositionAndAngle, "angle", [-1, 101]),
    (SetCoverPositionAndAngle, "repositioning_mode", [3, -1, True, None]),
    (SetCoverPositionAndAngle, "lock_mode", [3, 6, 8, 1.0, "ALARM"]),
    (SetCoverParameters, "vertical_run_time", [0, 4.99, 300.1, 30000]),
    (SetCoverParameters, "rotation_time", [0.005, 2.55, 500]),
    (SetCoverParameters, "alarm_action", [4, 6, 8]),
    (SetFanSpeed, "fan_speed", [101, 252, 256, -1]),
    (SetFanSpeed, "room_size_reference", [4, None]),
    (SetFanSpeed, "room_size", [16]),
    (SetActuatorOutput, "output_value", [True, 50.0]),
    (QueryActuatorMeasurement, "query_power", [1]),
    (SetValvePosition, "position", [101]),
    (SetValveSetpoint, "room_temperature", [40.5]),
    (SetValveService, "close", [None]),
]


def cases(table):
    return [
        pytest.param(cls, name, value, id=f"{cls.__name__}-{name}-{value!r}")
        for cls, name, values in table
        for value in values
    ]


@pytest.mark.parametrize(("cls", "name", "value"), cases(VALID))
def test_value_in_the_range_is_taken(cls, name, value):
    instruction = cls(**{**BASE[cls], name: value})

    assert getattr(instruction, name) == value


@pytest.mark.parametrize(("cls", "name", "value"), cases(INVALID))
def test_value_outside_the_range_is_refused(cls, name, value):
    with pytest.raises(ValueError, match=f"^{name} must be "):
        cls(**{**BASE[cls], name: value})


def test_message_names_the_allowed_values():
    with pytest.raises(ValueError) as error:
        SetCoverPositionAndAngle(lock_mode=5)

    assert str(error.value) == (
        "lock_mode must be one of NO_CHANGE (0), BLOCKAGE (1), ALARM (2), UNBLOCK (7), got 5"
    )


def test_range_message_names_the_allowed_values():
    with pytest.raises(ValueError) as error:
        SetCoverParameters(rotation_time=5)

    assert str(error.value) == (
        "rotation_time must be 0 or a number from 0.01 to 2.54 or None, got 5"
    )


def test_numbers_of_modes_become_enum_members():
    """Code that gives the numbers of the profile still works."""
    instruction = SetCoverPositionAndAngle(repositioning_mode=2, lock_mode=7)

    assert instruction.repositioning_mode is CoverRepositioningMode.DOWN_FIRST
    assert instruction.lock_mode is CoverLockMode.UNBLOCK
    assert SetCoverParameters(alarm_action=3).alarm_action is CoverAlarmAction.GO_DOWN
    switch = SetActuatorOutput(output_value=50, dim_mode=4)
    assert switch.dim_mode is ActuatorDimMode.STOP
    fan = SetFanSpeed(fan_speed=50, room_size_reference=0)
    assert fan.room_size_reference is FanRoomSizeReference.USED


@pytest.mark.parametrize(
    ("eep", "instruction", "field", "raw"),
    [
        *(
            ("D2-01-12", SetActuatorOutput(output_value=50, dim_mode=mode), "DV", raw)
            for mode, raw in [
                (ActuatorDimMode.IMMEDIATE, 0),
                (ActuatorDimMode.TIMER_1, 1),
                (ActuatorDimMode.TIMER_2, 2),
                (ActuatorDimMode.TIMER_3, 3),
                (ActuatorDimMode.STOP, 4),
            ]
        ),
        *(
            ("D2-20-02", SetFanSpeed(50, room_size_reference=reference), "RSR", raw)
            for reference, raw in [
                (FanRoomSizeReference.USED, 0),
                (FanRoomSizeReference.NOT_USED, 1),
                (FanRoomSizeReference.DEFAULT, 2),
                (FanRoomSizeReference.NO_CHANGE, 3),
            ]
        ),
    ],
)
def test_modes_are_encoded_as_the_numbers_of_the_profile(eep, instruction, field, raw):
    encode = EEP_SPECIFICATIONS[EEP(eep)].encoders[instruction.action]

    assert encode(instruction, {}).raw[field] == raw
