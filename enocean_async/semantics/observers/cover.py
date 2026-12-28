"""Observer that reports the position, angle and movement of a cover."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from time import time
from typing import TYPE_CHECKING

from ..observable import Observable
from ..observation import Observation, ObservationSource
from ..observer_factory import ObserverFactory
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


@dataclass
class CoverObserver(Observer):
    """Observer that emits position and angle updates for blinds/cover devices."""

    message_type_id: int = 4
    """Message type ID to listen to (4 for D2-05 'Reply position and angle',
    7 for A5-38-08 CMD=7 incoming status)."""

    channel: int | None = None
    """0-indexed CHN this observer is scoped to (D2-05-01, 4 channels). ``None`` (default)
    means a single-channel device: no CHN filtering, entity id is ``"cover"``."""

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

    @property
    def _entity_id(self) -> str:
        return "cover" if self.channel is None else f"ch{self.channel + 1}_cover"

    def _decode_impl(self, message: EEPMessage) -> None:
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

        pos_entity = message.values.get(Observable.POSITION)
        ang_entity = message.values.get(Observable.ANGLE)

        pos_value = pos_entity.value if pos_entity else None
        ang_value = ang_entity.value if ang_entity else None

        values: dict = {}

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
                    device=self.device_address,
                    entity=self._entity_id,
                    values=values,
                    timestamp=current_time,
                    source=ObservationSource.TELEGRAM,
                )
            )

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
        """Cancel the watchdog and forget the pace of the movement."""
        if self._watchdog_handle is not None:
            self._watchdog_handle.cancel()
            self._watchdog_handle = None
        self._last_movement = None
        self._longest_interval = 0.0

    def _on_watchdog_timeout(self) -> None:
        """Called when the watchdog fires; emits stopped state."""
        self._end_movement()
        self._emit(
            Observation(
                device=self.device_address,
                entity=self._entity_id,
                values={Observable.COVER_STATE: "stopped"},
                timestamp=time(),
                source=ObservationSource.TIMER,
            )
        )

    def stop(self) -> None:
        """Cancel the watchdog timer and forget the last position.

        A movement after it is watched again. The cover may have moved while stopped, so the
        next position is not compared with the old one.
        """
        self._end_movement()
        self._previous_position = None

    def _derive_cover_state(self, current_pos: int) -> str | None:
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
    return ObserverFactory(
        factory=lambda addr, cb: CoverObserver(
            device_address=addr,
            on_observation=cb,
            message_type_id=message_type_id,
            channel=channel,
        ),
    )
