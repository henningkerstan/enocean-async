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
