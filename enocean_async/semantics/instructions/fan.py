"""Typed instructions for fan speed control (D2-20-02)."""

from dataclasses import dataclass
from enum import IntEnum
from typing import ClassVar

from ..action import Action
from ..instruction import Instruction


class FanRoomSizeReference(IntEnum):
    """Whether a fan takes the room size into account (RSR field of D2-20-02)."""

    USED = 0
    """Take the room size into account."""

    NOT_USED = 1
    """Ignore the room size."""

    DEFAULT = 2
    """As the fan does by default."""

    NO_CHANGE = 3
    """Leave it as it is."""


@dataclass
class SetFanSpeed(Instruction):
    """Set the fan speed of a controlled ventilation unit."""

    action: ClassVar[Action] = Action.SET_FAN_SPEED

    fan_speed: int
    """FS field: 0–100 = percentage, 253 = Auto, 254 = Default, 255 = No change."""

    room_size_reference: FanRoomSizeReference = FanRoomSizeReference.NO_CHANGE
    """Whether the fan takes the room size into account."""

    room_size: int = 15
    """RS field: 0–14 = size ranges, 15 = No change."""

    def __post_init__(self) -> None:
        self._check_whole_number("fan_speed", range(101), range(253, 256))
        self._convert_to_enum("room_size_reference", FanRoomSizeReference)
        self._check_whole_number("room_size", range(16))
