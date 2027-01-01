"""Typed instructions for electronic switches and dimmers (D2-01)."""

from dataclasses import dataclass
from enum import IntEnum
from typing import ClassVar

from ..action import Action
from ..instruction import Instruction


class ActuatorDimMode(IntEnum):
    """How a D2-01 actuator goes to a new output value (DV field)."""

    IMMEDIATE = 0
    """Switch to it at once."""

    TIMER_1 = 1
    """Dim to it, at the speed of dim timer 1."""

    TIMER_2 = 2
    """Dim to it, at the speed of dim timer 2."""

    TIMER_3 = 3
    """Dim to it, at the speed of dim timer 3."""

    STOP = 4
    """Stop dimming."""


@dataclass
class SetActuatorOutput(Instruction):
    """Set the output value of one or all channels of a D2-01 actuator (CMD 0x1).

    Raises:
        ValueError: If *output_value* or *dim_mode* is a value the profile does not use.
    """

    action: ClassVar[Action] = Action.SET_ACTUATOR_OUTPUT

    output_value: int
    """OV field: 0=OFF, 1–100=percentage ON, 127 (0x7F)=output value not valid/not applicable
    (e.g. to stop dimming)."""

    dim_mode: ActuatorDimMode = ActuatorDimMode.IMMEDIATE
    """How the actuator goes to the output value."""

    def __post_init__(self) -> None:
        self._check_whole_number("output_value", range(101), 0x7F)
        self._convert_to_enum("dim_mode", ActuatorDimMode)


@dataclass
class QueryActuatorStatus(Instruction):
    """Request the status of one or all channels of a D2-01 actuator (CMD 0x3)."""

    action: ClassVar[Action] = Action.QUERY_ACTUATOR_STATUS


@dataclass
class QueryActuatorMeasurement(Instruction):
    """Request an energy or power measurement from a D2-01 actuator (CMD 0x6)."""

    action: ClassVar[Action] = Action.QUERY_ACTUATOR_MEASUREMENT

    query_power: bool = False
    """qu field: False=query energy, True=query power."""

    def __post_init__(self) -> None:
        self._check_flag("query_power")
