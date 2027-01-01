"""Typed instructions for cover / blind / shutter control."""

from dataclasses import dataclass
from typing import ClassVar

from ..action import Action
from ..instruction import Instruction


@dataclass
class CoverSetPositionAndAngle(Instruction):
    """Move a cover to a specific vertical position and rotation angle.

    ``position`` and ``angle`` are in percent (0–100), as ``Observable.POSITION`` and
    ``Observable.ANGLE`` report them. Pass ``None`` to leave the current value unchanged.
    """

    action: ClassVar[Action] = Action.COVER_SET_POSITION_AND_ANGLE

    position: int | None = None
    """Vertical position in percent, 0 = closed, 100 = fully open (as Home Assistant counts),
    or None to keep the current position.

    A5-38-08 cannot keep the position: an instruction without one raises ValueError."""

    angle: int | None = None
    """Rotation angle in percent (0–100), as the device counts it, or None to keep the current angle.

    A5-38-08 cannot keep the angle: None sends 0°, which is 0 % with its default angle range."""

    repositioning_mode: int | None = None
    """REPO field (D2-05 only): 0 = directly to target, 1 = up first, 2 = down first. None takes the
    config entity ``repositioning_mode`` of the device, or 0 if the position is to be kept."""

    lock_mode: int = 0
    """LOCK field (D2-05-00 only): 0 = no change, 1 = set blockage, 2 = set alarm, 7 = unblock."""

    def __post_init__(self) -> None:
        self._check_whole_number("position", range(101), optional=True)
        self._check_whole_number("angle", range(101), optional=True)
        self._check_whole_number("repositioning_mode", range(3), optional=True)
        self._check_whole_number("lock_mode", range(3), 7)


@dataclass
class CoverStop(Instruction):
    """Stop cover movement immediately."""

    action: ClassVar[Action] = Action.COVER_STOP


@dataclass
class CoverQueryPositionAndAngle(Instruction):
    """Request the current position and angle from a cover actuator."""

    action: ClassVar[Action] = Action.COVER_QUERY_POSITION_AND_ANGLE


@dataclass
class CoverOpen(Instruction):
    """Open the cover/shutter fully."""

    action: ClassVar[Action] = Action.COVER_OPEN


@dataclass
class CoverClose(Instruction):
    """Close the cover/shutter fully."""

    action: ClassVar[Action] = Action.COVER_CLOSE


@dataclass
class CoverSetParameters(Instruction):
    """Configure the timing parameters of a D2-05 blind actuator (CMD 5 – Set Parameters).

    Only supported by D2-05 types 0x00 and 0x01.
    """

    action: ClassVar[Action] = Action.COVER_SET_PARAMETERS

    vertical_run_time_ms: int | None = None
    """Measured duration of a full vertical run, in ms (5000–300000). None = do not change."""

    rotation_time_ms: int | None = None
    """Measured duration of a full slat rotation, in ms (10–2540); 0 = no rotation. None = do not change."""

    alarm_action: int = 7
    """AA field: 0 = no action, 1 = immediate stop, 2 = go up (0%), 3 = go down (100%), 7 = no change (default)."""

    def __post_init__(self) -> None:
        self._check_whole_number(
            "vertical_run_time_ms", range(5000, 300001), optional=True
        )
        self._check_whole_number("rotation_time_ms", 0, range(10, 2541), optional=True)
        self._check_whole_number("alarm_action", range(4), 7)
