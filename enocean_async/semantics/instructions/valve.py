"""Typed commands for valve actuators (A5-20-01)."""

from dataclasses import dataclass
from typing import ClassVar

from ..instructable import Instructable
from ..instruction import Instruction


@dataclass
class SetValvePosition(Instruction):
    """Set the position of a valve actuator.

    A battery powered actuator listens only right after it has sent a telegram; the gateway
    therefore keeps the command and sends it as the answer to the actuator's next telegram.
    """

    action: ClassVar[Instructable] = Instructable.SET_VALVE_POSITION

    position: int
    """Valve position in %: 0 = closed, 100 = fully open."""


@dataclass
class SetValveSetpoint(Instruction):
    """Give a valve actuator a temperature set point; it then regulates the room itself.

    The actuator needs the room temperature with it: it compares the two, and keeps regulating
    against the last room temperature it got. Send the command again when the room temperature
    changes. As with ``SetValvePosition``, the gateway sends the command as the answer to the
    actuator's next telegram.
    """

    action: ClassVar[Instructable] = Instructable.SET_VALVE_SETPOINT

    setpoint: float
    """Set point in °C, 0 to 40."""

    room_temperature: float
    """Current room temperature in °C, 0 to 40, e.g. of a room sensor."""
