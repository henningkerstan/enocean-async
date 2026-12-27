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

    summer_mode: bool = False
    """Summer mode: the actuator sends every 8 hours instead of every 10 minutes, to save energy."""

    inverted: bool = False
    """Inverted set point, for a normally open valve body: 60 % then means 40 %."""

    def __post_init__(self) -> None:
        self._check_whole_number("position", range(101))
        self._check_flag("summer_mode", "inverted")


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

    summer_mode: bool = False
    """Summer mode: the actuator sends every 8 hours instead of every 10 minutes, to save energy."""

    inverted: bool = False
    """The bit "set point inverse", for a normally open valve body; what it does with a
    temperature set point is not documented."""

    def __post_init__(self) -> None:
        self._check_number("setpoint", 0, 40)
        self._check_number("room_temperature", 0, 40)
        self._check_flag("summer_mode", "inverted")


@dataclass
class SetValveService(Instruction):
    """Put a valve actuator into service mode, and let it do one of its service runs.

    In service mode the actuator does not regulate itself; it goes to ``position``, unless a run
    to the mounting position or to 0 % is asked for. A command without service mode ends it
    (seen with ``SetValvePosition``). As the other valve commands, it is sent as the answer to
    each of the actuator's telegrams until another command replaces it, so a run asked for here
    is asked for again and again; follow it with ``SetValvePosition`` once it is done. Whether
    the actuator then starts a run again is not known.
    """

    action: ClassVar[Instructable] = Instructable.SET_VALVE_SERVICE

    position: int
    """Valve position in % to go to in service mode; ignored with ``mounting_position`` or
    ``close``."""

    mounting_position: bool = False
    """Go to the mounting position."""

    close: bool = False
    """Drive to 0 %, also from the mounting position."""

    run_init: bool = False
    """Initialise again."""

    def __post_init__(self) -> None:
        self._check_whole_number("position", range(101))
        self._check_flag("mounting_position", "close", "run_init")
