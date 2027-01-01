"""Typed instructions for cover / blind / shutter control."""

from dataclasses import dataclass
from enum import IntEnum
from typing import ClassVar

from ..action import Action
from ..instruction import Instruction


class CoverRepositioningMode(IntEnum):
    """How a cover goes to a position (REPO field of D2-05)."""

    DIRECT = 0
    """Directly to the position."""

    UP_FIRST = 1
    """Fully up, then to the position."""

    DOWN_FIRST = 2
    """Fully down, then to the position."""


class CoverLockMode(IntEnum):
    """What an instruction does to the lock of a cover (LOCK field of D2-05)."""

    NO_CHANGE = 0
    """Leave the lock as it is."""

    BLOCKAGE = 1
    """Set the blockage mode."""

    ALARM = 2
    """Set the alarm mode."""

    UNBLOCK = 7
    """End the blockage or alarm mode."""


class CoverAlarmAction(IntEnum):
    """What a cover does in the alarm mode (AA field of D2-05)."""

    NO_ACTION = 0
    """Nothing."""

    STOP = 1
    """Stop immediately."""

    GO_UP = 2
    """Go fully up (open)."""

    GO_DOWN = 3
    """Go fully down (closed)."""

    NO_CHANGE = 7
    """Leave the action set before."""


@dataclass
class SetCoverPositionAndAngle(Instruction):
    """Move a cover to a specific vertical position and rotation angle.

    ``position`` and ``angle`` are in percent (0–100), as ``Observable.POSITION`` and
    ``Observable.ANGLE`` report them. Pass ``None`` to leave the current value unchanged.
    """

    action: ClassVar[Action] = Action.SET_COVER_POSITION_AND_ANGLE

    position: int | None = None
    """Vertical position in percent, 0 = closed, 100 = fully open (as Home Assistant counts),
    or None to keep the current position.

    A5-38-08 cannot keep the position: an instruction without one raises ValueError."""

    angle: int | None = None
    """Rotation angle in percent (0–100), as the device counts it, or None to keep the current angle.

    A5-38-08 cannot keep the angle: None sends 0°, which is 0 % with its default angle range."""

    repositioning_mode: CoverRepositioningMode = CoverRepositioningMode.DIRECT
    """Whether the cover moves to an end position first (D2-05 only).

    A cover may ignore an instruction with a mode it does not support: the NodOn SIN-2-RS-01 does
    not move or answer with ``UP_FIRST``."""

    lock_mode: CoverLockMode = CoverLockMode.NO_CHANGE
    """Whether the cover is locked or unlocked (D2-05 only)."""

    def __post_init__(self) -> None:
        self._check_whole_number("position", range(101), optional=True)
        self._check_whole_number("angle", range(101), optional=True)
        self._convert_to_enum("repositioning_mode", CoverRepositioningMode)
        self._convert_to_enum("lock_mode", CoverLockMode)


@dataclass
class StopCover(Instruction):
    """Stop cover movement immediately."""

    action: ClassVar[Action] = Action.STOP_COVER


@dataclass
class QueryCoverPositionAndAngle(Instruction):
    """Request the current position and angle from a cover actuator."""

    action: ClassVar[Action] = Action.QUERY_COVER_POSITION_AND_ANGLE


@dataclass
class OpenCover(Instruction):
    """Open the cover/shutter fully."""

    action: ClassVar[Action] = Action.OPEN_COVER


@dataclass
class CloseCover(Instruction):
    """Close the cover/shutter fully."""

    action: ClassVar[Action] = Action.CLOSE_COVER


@dataclass
class SetCoverParameters(Instruction):
    """Configure the timing parameters of a D2-05 blind actuator (CMD 5 – Set Parameters).

    Only supported by D2-05 types 0x00 and 0x01.
    """

    action: ClassVar[Action] = Action.SET_COVER_PARAMETERS

    vertical_run_time_ms: int | None = None
    """Measured duration of a full vertical run, in ms (5000–300000). None = do not change."""

    rotation_time_ms: int | None = None
    """Measured duration of a full slat rotation, in ms (10–2540); 0 = no rotation. None = do not change."""

    alarm_action: CoverAlarmAction = CoverAlarmAction.NO_CHANGE
    """What the cover does in the alarm mode."""

    def __post_init__(self) -> None:
        self._check_whole_number(
            "vertical_run_time_ms", range(5000, 300001), optional=True
        )
        self._check_whole_number("rotation_time_ms", 0, range(10, 2541), optional=True)
        self._convert_to_enum("alarm_action", CoverAlarmAction)
