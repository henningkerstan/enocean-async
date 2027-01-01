"""Observer that reports the position, angle and movement of a cover."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import math
from time import time
from typing import TYPE_CHECKING, Any

from ..entity import Entity, EntityCategory, EnumOptions
from ..instruction import Instruction
from ..instructions.cover import (
    CoverClose,
    CoverOpen,
    CoverSetPositionAndAngle,
    CoverStop,
)
from ..observable import Observable
from ..observation import Observation, ObservationSource
from ..types import DeviceConfig, ObserverFactory
from .observer import Observer

if TYPE_CHECKING:
    from ...eep.message import EEPMessage

# A moving cover has stopped if its next position is overdue. How often it sends one depends
# on the cover: some send one only every 10 % of the way, which takes several seconds. So the
# watchdog waits this long (in seconds) after the first position of a movement ...
COVER_WATCHDOG_TIMEOUT = 10.0
# ... and then this many times the longest interval between two positions of the movement,
# but not less than the minimum (in seconds)
COVER_WATCHDOG_INTERVAL_FACTOR = 1.5
COVER_WATCHDOG_MIN_TIMEOUT = 1.5

# Some covers answer an instruction at once with the position they are at, before they move or when
# they have stopped. A position within this time (in seconds) after an instruction is taken as such
# an answer. A cover that stands still may not answer a stop: it has then stopped after this time.
COVER_ANSWER_TIME = 2.0

REPOSITIONING_MODE = "repositioning_mode"
"""Config entity: whether the cover moves to an end position before it goes to a position."""

_REPOSITIONING_MODES = ("direct", "up_first", "down_first")
"""The options of the config entity, in the order of ``CoverSetPositionAndAngle.repositioning_mode``."""

REPOSITIONING_MODE_ENTITY = Entity(
    id=REPOSITIONING_MODE,
    config_spec=EnumOptions(options=_REPOSITIONING_MODES, default="direct"),
    category=EntityCategory.CONFIG,
)


def effective_repositioning_mode(
    instruction: CoverSetPositionAndAngle, config: DeviceConfig
) -> int:
    """The repositioning mode of the instruction or, if it has none, of the device's config.

    The config applies only to an instruction with a position: to turn the slats, the cover need
    not leave its position.
    """
    if instruction.repositioning_mode is not None:
        return instruction.repositioning_mode
    if instruction.position is None:
        return 0
    return _REPOSITIONING_MODES.index(config.get(REPOSITIONING_MODE, "direct"))


@dataclass
class CoverObserver(Observer):
    """Observer that emits position and angle updates for blinds/cover devices.

    The state follows from how the position changes. The instructions sent to the cover help to
    understand its positions: whether one is the answer to an instruction, and where the movement ends.
    """

    message_type_id: int = 4
    """Message type ID to listen to (4 for D2-05 'Reply position and angle',
    7 for A5-38-08 CMD=7 incoming status)."""

    channel: int | None = None
    """0-indexed CHN this observer is scoped to (D2-05-01, 4 channels). ``None`` (default)
    means a single-channel device: no CHN filtering, entity id is ``"cover"``."""

    _config: DeviceConfig = field(default_factory=dict, init=False, repr=False)
    """The config of the device, for its repositioning mode."""

    _previous_position: int | None = field(default=None, init=False, repr=False)
    """Track previous position to derive cover state from movement."""

    _watchdog_handle: asyncio.TimerHandle | None = field(
        default=None, init=False, repr=False
    )
    """Watchdog timer handle to detect when cover movement has stopped."""

    _last_movement: float | None = field(default=None, init=False, repr=False)
    """Loop time of the last position of the current movement, None if the cover does not move."""

    _longest_interval: float = field(default=0.0, init=False, repr=False)
    """Longest interval in seconds between two positions of the current movement."""

    _instruction: Instruction | None = field(default=None, init=False, repr=False)
    """The last instruction to move or stop the cover."""

    _target: int | None = field(default=None, init=False, repr=False)
    """Position the cover was sent to, None if unknown or once the movement is over."""

    _replaced_target: int | None = field(default=None, init=False, repr=False)
    """The target before the last instruction, which still holds if that is not sent."""

    _answer_end: float | None = field(default=None, init=False, repr=False)
    """Loop time until which a position is the answer to the last instruction, None if it has none."""

    _stop_handle: asyncio.TimerHandle | None = field(
        default=None, init=False, repr=False
    )
    """Timer that ends the movement if the cover does not answer a stop."""

    @property
    def _entity(self) -> str:
        return "cover" if self.channel is None else f"ch{self.channel + 1}_cover"

    def _observe(self, message: EEPMessage) -> None:
        if not message.decoded:
            return

        if (
            message.message_type is None
            or message.message_type.id != self.message_type_id
        ):
            return

        if self.channel is not None and message.raw.get("CHN") != self.channel:
            return

        current_time = time()

        position = message.values.get(Observable.POSITION)
        angle = message.values.get(Observable.ANGLE)

        pos_value: int | None = position.value if position else None
        ang_value: int | None = angle.value if angle else None

        values: dict[Observable, Any] = {}

        if pos_value is not None:
            values[Observable.POSITION] = pos_value

            # Derive cover state from position changes
            cover_state = self._derive_cover_state(pos_value)
            if cover_state is not None:
                values[Observable.COVER_STATE] = cover_state

                # Restart watchdog timer if cover is moving
                if cover_state in ("opening", "closing"):
                    self._restart_watchdog()
                else:
                    # stopped, or at an end position (open, closed): the movement is over,
                    # and the watchdog must not report "stopped" after it
                    self._end_movement()
            self._previous_position = pos_value

        if ang_value is not None:
            values[Observable.ANGLE] = ang_value

        if values:
            self._emit(
                Observation(
                    device=self.device,
                    entity=self._entity,
                    values=values,
                    timestamp=current_time,
                    source=ObservationSource.TELEGRAM,
                )
            )

    def apply_config(self, config: DeviceConfig) -> None:
        """Take over the repositioning mode; it applies from the next instruction on."""
        self._config = config

    def notify_instruction(self, instruction: Instruction) -> None:
        """Remember where the instruction sends the cover, to understand its next positions."""
        if instruction.entity not in ("", self._entity):
            return
        target: int | None = None
        match instruction:
            case CoverOpen():
                target = 100
            case CoverClose():
                target = 0
            case CoverSetPositionAndAngle():
                # With a repositioning the cover first moves to an end position, and with a lock
                # it may not move at all: then only its positions tell what it does
                if (
                    not effective_repositioning_mode(instruction, self._config)
                    and not instruction.lock_mode
                ):
                    target = instruction.position
            case CoverStop():
                pass
            case _:
                return
        self._cancel_stop_timer()
        self._instruction = instruction
        self._replaced_target, self._target = self._target, target
        # Until it is sent, there is no saying when the answer is due
        has_answer = target is not None or isinstance(instruction, CoverStop)
        self._answer_end = math.inf if has_answer else None

    def notify_instruction_result(self, instruction: Instruction, sent: bool) -> None:
        """Wait for the answer, or forget an instruction the cover did not get."""
        if instruction is not self._instruction:
            return  # not for this cover, or replaced by a later one
        if not sent:
            self._instruction = None
            self._target = self._replaced_target
            self._answer_end = None
            return
        if self._answer_end is None:
            return
        loop = asyncio.get_running_loop()
        self._answer_end = loop.time() + COVER_ANSWER_TIME
        if isinstance(instruction, CoverStop) and self._watchdog_handle is not None:
            self._stop_handle = loop.call_later(
                COVER_ANSWER_TIME, self._on_watchdog_timeout
            )

    def _is_answer(self) -> bool:
        """Whether a position received now is the answer to the last instruction."""
        return (
            self._answer_end is not None
            and asyncio.get_running_loop().time() < self._answer_end
        )

    def _cancel_stop_timer(self) -> None:
        """Do not wait for the answer to a stop any more."""
        if self._stop_handle is not None:
            self._stop_handle.cancel()
            self._stop_handle = None

    def _restart_watchdog(self) -> None:
        """Cancel existing watchdog and schedule a new one, at the pace the cover sends its positions."""
        if self._watchdog_handle is not None:
            self._watchdog_handle.cancel()
            self._watchdog_handle = None
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        now = loop.time()
        timeout = COVER_WATCHDOG_TIMEOUT
        if self._is_answer():
            # It comes at any time between two regular positions: it says nothing about the pace
            self._last_movement = None
            self._longest_interval = 0.0
            self._watchdog_handle = loop.call_later(timeout, self._on_watchdog_timeout)
            return
        if self._last_movement is not None:
            self._longest_interval = max(
                self._longest_interval, now - self._last_movement
            )
            timeout = max(
                COVER_WATCHDOG_MIN_TIMEOUT,
                COVER_WATCHDOG_INTERVAL_FACTOR * self._longest_interval,
            )
        self._last_movement = now
        self._watchdog_handle = loop.call_later(timeout, self._on_watchdog_timeout)

    def _end_movement(self) -> None:
        """Cancel the timers and forget the pace and the target of the movement."""
        self._cancel_stop_timer()
        self._target = None
        if self._watchdog_handle is not None:
            self._watchdog_handle.cancel()
            self._watchdog_handle = None
        self._last_movement = None
        self._longest_interval = 0.0

    def _on_watchdog_timeout(self) -> None:
        """Called when the next position or the answer to a stop is overdue; emits the state at rest."""
        self._end_movement()
        # At an end position the cover was sent away from it, but did not move
        state = self._state_at_rest(self._previous_position)
        self._emit(
            Observation(
                device=self.device,
                entity=self._entity,
                values={Observable.COVER_STATE: state},
                timestamp=time(),
                source=ObservationSource.TIMER,
            )
        )

    def stop(self) -> None:
        """Cancel the timers and forget the last position and the last instruction.

        A movement after it is watched again. The cover may have moved while stopped, so the
        next position is not compared with the old one.
        """
        self._end_movement()
        self._previous_position = None
        self._instruction = None
        self._answer_end = None

    @staticmethod
    def _state_at_rest(position: int | None) -> str:
        """State of a cover that does not move (100 = open, 0 = closed)."""
        if position == 100:
            return "open"
        if position == 0:
            return "closed"
        return "stopped"

    def _derive_cover_state(self, current_pos: int) -> str | None:
        """Derive cover state from the current position, the last instruction and the previous position."""
        is_answer = self._is_answer()
        if is_answer and isinstance(self._instruction, CoverStop):
            return self._state_at_rest(current_pos)

        if self._target is not None:
            if current_pos == self._target:
                # The movement is over: what comes next is no answer any more
                self._answer_end = None
                return self._state_at_rest(current_pos)
            direction = "opening" if current_pos < self._target else "closing"
            if is_answer:
                return direction

        state = self._derive_state_from_positions(current_pos)
        if self._target is not None and state in ("opening", "closing"):
            if state != direction:
                self._target = None  # moved by another controller, e.g. a wall switch
        return state

    def _derive_state_from_positions(self, current_pos: int) -> str | None:
        """Derive cover state from current position and previous position (100 = open, 0 = closed)."""

        if current_pos == 100:
            return "open"
        elif current_pos == 0:
            return "closed"

        if self._previous_position is None:
            # first position between the ends: whether it moves is unknown until the next one
            return None

        # Position changed, determine direction of movement
        if current_pos > self._previous_position:
            return "opening"
        elif current_pos < self._previous_position:
            return "closing"
        else:
            return "stopped"  # the same position as before: not moving


def cover_factory(
    message_type_id: int = 4, channel: int | None = None
) -> ObserverFactory:
    """Return an ``ObserverFactory`` that creates a ``CoverObserver``.

    Args:
        message_type_id: Message type to listen to.  Use ``4`` for D2-05
            (``Reply position and angle``) and ``7`` for A5-38-08 CMD=7 status.
        channel: 0-indexed CHN this observer is scoped to (D2-05-01, 4 channels).
            ``None`` (default) for single-channel devices.
    """
    return lambda device, on_observation: CoverObserver(
        device=device,
        on_observation=on_observation,
        message_type_id=message_type_id,
        channel=channel,
    )
