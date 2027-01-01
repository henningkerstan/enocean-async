"""Observers that turn the telegrams of rocker switches and push buttons into button events."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
from time import time
from types import MappingProxyType
from typing import TYPE_CHECKING

from ..entity import Entity, EntityCategory, NumberRange
from ..observable import Observable
from ..observation import Observation, ObservationSource
from ..types import DeviceConfig, ObserverFactory
from .observer import Observer

_logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ...eep.message import EEPMessage

# The values of Observable.BUTTON_EVENT that a button infers from its press and release telegrams.
# They are not the texts "pressed" and "released" to which the fields of those telegrams decode.
PRESS_START = "press_start"
SINGLE_PRESS = "single_press"
LONG_PRESS_START = "long_press_start"
LONG_PRESS_END = "long_press_end"
PRESS_RELEASE_EVENTS = MappingProxyType(
    {
        Observable.BUTTON_EVENT: frozenset(
            {PRESS_START, SINGLE_PRESS, LONG_PRESS_START, LONG_PRESS_END}
        )
    }
)
"""``Entity.possible_enum_values`` of a button whose telegrams report its press and release, e.g. a button
of a rocker switch: single and long presses are inferred from the time between the two."""

HOLD_THRESHOLD = "hold_threshold"
"""Config entity: seconds after which a press is a hold; 0 for no hold."""

RELEASE_TIMEOUT = "release_timeout"
"""Config entity: seconds after the hold after which a held button counts as released, if no release telegram arrives; 0 for no timeout."""

DEFAULT_HOLD_THRESHOLD = 0.5
DEFAULT_RELEASE_TIMEOUT = 10.0

BUTTON_CONFIG_ENTITIES = (
    Entity(
        id=HOLD_THRESHOLD,
        config_spec=NumberRange(
            min_value=0.0,
            max_value=2.0,
            step=0.1,
            unit="s",
            default=DEFAULT_HOLD_THRESHOLD,
        ),
        category=EntityCategory.CONFIG,
    ),
    Entity(
        id=RELEASE_TIMEOUT,
        config_spec=NumberRange(
            min_value=0.0,
            max_value=300.0,
            step=1.0,
            unit="s",
            default=DEFAULT_RELEASE_TIMEOUT,
        ),
        category=EntityCategory.CONFIG,
    ),
)
"""Config entities ``hold_threshold`` and ``release_timeout``; every profile with button events lists them.

A ``hold_threshold`` of 0 means no hold: a press is never held, its release telegram makes it a click,
and the release timeout does not apply, as it ends a hold. A switch whose rocker stays where it is put
and that sends no release telegram then reports one ``press_start`` per switching.

A ``release_timeout`` of 0 means no timeout: a button stays pressed until its release telegram comes,
as needed for a switch or contact that stays closed, such as a key card in a card switch.
"""

PUSH_BUTTON = "button"
"""Entity ID of the one button of an F6-01-01 push button."""

ROCKER_BUTTONS = frozenset({"a0", "a1", "b0", "b1", "c0", "c1", "d0", "d1"})
"""Entity IDs of the buttons of rocker switches: up to four rockers (F6-03) with two buttons each."""


@dataclass
class ButtonObserver(Observer):
    """Base observer for button devices.

    Provides timing-based state machine behavior for:
    - press_start: Initial press event (fires immediately on button press)
    - single_press: Short press (fires upon release if the hold threshold has not elapsed yet)
    - long_press_start: Long press — emitted when hold threshold is exceeded while button is still pressed (never with a threshold of 0)
    - long_press_end: Button released after a hold (fires on release telegram, or ``release_timeout``
      after the hold)
    """

    _hold_threshold: float = DEFAULT_HOLD_THRESHOLD
    """Time in seconds to consider a press as a "hold"; 0 for no hold. Set from the config entity ``hold_threshold``."""

    _release_timeout: float = DEFAULT_RELEASE_TIMEOUT
    """Time in seconds after the hold after which a button is considered released, if no release telegram was received; 0 for no timeout, and none with a hold threshold of 0, as a press is then never held. Set from the config entity ``release_timeout``."""

    _last_pressed_timestamps: dict[str, float] = field(default_factory=dict)
    """Timestamp of the last press event (for each button ID)."""

    _button_was_held: dict[str, bool] = field(default_factory=dict)
    """Indicates whether the button was held (for each button ID)."""

    _hold_timers: dict[str, asyncio.TimerHandle] = field(default_factory=dict)
    """Hold timers for each button ID, to track when to emit `long_press_start` events (after hold threshold elapses)."""

    _release_timers: dict[str, asyncio.TimerHandle] = field(default_factory=dict)
    """Release timers for each held button ID, to emit `long_press_end` events if no release telegram comes (timeout)."""

    def apply_config(self, config: DeviceConfig) -> None:
        """Take over the thresholds; they apply from the next press on."""
        if config.get(HOLD_THRESHOLD) is not None:
            self._hold_threshold = float(config[HOLD_THRESHOLD])
        if config.get(RELEASE_TIMEOUT) is not None:
            self._release_timeout = float(config[RELEASE_TIMEOUT])

    def _emit_held(self, button_id: str) -> None:
        """Emit long_press_start event (called by hold timer), and start the release timeout."""
        if button_id not in self._last_pressed_timestamps:
            return

        self._hold_timers.pop(button_id, None)
        self._button_was_held[button_id] = True

        # the timeout counts from the hold, so that it can only end a hold: started with the
        # press, a timeout shorter than the hold threshold would release a button never held
        if self._release_timeout > 0:
            self._release_timers[button_id] = asyncio.get_running_loop().call_later(
                self._release_timeout, self._emit_released, button_id
            )

        self._emit(
            Observation(
                device=self.device,
                entity=button_id,
                values={Observable.BUTTON_EVENT: LONG_PRESS_START},
                timestamp=time(),
                source=ObservationSource.TIMER,
            )
        )

    def _emit_released(self, button_id: str) -> None:
        """Emit long_press_end event (called by release-timeout timer)."""
        if button_id not in self._last_pressed_timestamps:
            return

        if button_id in self._hold_timers:
            self._hold_timers[button_id].cancel()
            del self._hold_timers[button_id]

        self._emit(
            Observation(
                device=self.device,
                entity=button_id,
                values={Observable.BUTTON_EVENT: LONG_PRESS_END},
                timestamp=time(),
                source=ObservationSource.TIMER,
            )
        )

        if button_id in self._release_timers:
            del self._release_timers[button_id]

        # the button counts as released: a late release telegram or the next press must not release it again
        del self._last_pressed_timestamps[button_id]
        self._button_was_held.pop(button_id, None)

    def _button_pressed(
        self, button_id: str, current_time: float | None = None
    ) -> None:
        """Handle a button press."""
        if current_time is None:
            current_time = time()
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            _logger.error("Cannot schedule button timers: no running event loop.")
            return

        # if button was held, emit a `long_press_end` event before emitting the new `press_start` event;
        # this can only happen if the release telegram got lost
        if self._button_was_held.get(button_id, False):
            self._emit(
                Observation(
                    device=self.device,
                    entity=button_id,
                    values={Observable.BUTTON_EVENT: LONG_PRESS_END},
                    timestamp=current_time,
                    source=ObservationSource.TELEGRAM,
                )
            )

        # emit press_start event
        self._emit(
            Observation(
                device=self.device,
                entity=button_id,
                values={Observable.BUTTON_EVENT: PRESS_START},
                timestamp=current_time,
                source=ObservationSource.TELEGRAM,
            )
        )

        # store press time and reset held state
        self._last_pressed_timestamps[button_id] = current_time
        self._button_was_held[button_id] = False

        # restart hold timer; with a threshold of 0 a press is never held
        if button_id in self._hold_timers:
            self._hold_timers[button_id].cancel()
            del self._hold_timers[button_id]
        if self._hold_threshold > 0:
            self._hold_timers[button_id] = loop.call_later(
                self._hold_threshold, self._emit_held, button_id
            )

        # the release timeout of an earlier hold ends with the new press; the hold timer starts
        # a new one once this press is held
        if button_id in self._release_timers:
            self._release_timers[button_id].cancel()
            del self._release_timers[button_id]

    def _button_released(self, button_id: str, current_time: float) -> None:
        """Handle a button release.

        The hold timer alone decides between a click and a hold: a press is held once the timer has
        fired, so a release that the event loop handles before the timer is a click.
        """
        if button_id not in self._last_pressed_timestamps:
            return  # release without prior press — ignore

        if button_id in self._hold_timers:
            self._hold_timers[button_id].cancel()
            del self._hold_timers[button_id]

        if button_id in self._release_timers:
            self._release_timers[button_id].cancel()
            del self._release_timers[button_id]

        was_held = self._button_was_held.get(button_id, False)

        if was_held:
            self._emit(
                Observation(
                    device=self.device,
                    entity=button_id,
                    values={Observable.BUTTON_EVENT: LONG_PRESS_END},
                    timestamp=current_time,
                    source=ObservationSource.TELEGRAM,
                )
            )
        else:
            self._emit(
                Observation(
                    device=self.device,
                    entity=button_id,
                    values={Observable.BUTTON_EVENT: SINGLE_PRESS},
                    timestamp=current_time,
                    source=ObservationSource.TELEGRAM,
                )
            )

        del self._last_pressed_timestamps[button_id]
        if button_id in self._button_was_held:
            del self._button_was_held[button_id]

    def stop(self) -> None:
        """Cancel all pending hold and release timers and forget the buttons that are pressed.

        The timers would have ended a press. Without them a press must not stay open: a later
        release telegram would be reported for it.
        """
        for handle in self._hold_timers.values():
            handle.cancel()
        self._hold_timers.clear()
        for handle in self._release_timers.values():
            handle.cancel()
        self._release_timers.clear()
        self._last_pressed_timestamps.clear()
        self._button_was_held.clear()


@dataclass
class RockerObserver(ButtonObserver):
    """Button observer for the rocker switches of F6-02 and F6-03.

    Handles the R1/EB/R2/SA fields and NU from the status. A pressed U-message (NU = 0) is
    ignored: it gives the number of buttons pressed, not which ones. A rocker value that names
    no button of the profile (R1 and R2 have 3 bits, of which F6-02 uses 0 to 3) is no press.
    """

    def _observe(self, message: EEPMessage) -> None:
        if not {"R1", "EB", "R2", "SA"}.issubset(message.decoded):
            return

        r1 = message.decoded["R1"].value
        eb = message.decoded["EB"].value
        sa = message.decoded["SA"].value
        r2 = message.decoded["R2"].value

        current_time = time()
        u_message = (
            "NU" in message.decoded and message.decoded["NU"].value == "U-message"
        )

        if eb == "pressed" and u_message:
            return
        if eb == "pressed" and r1 in ROCKER_BUTTONS:
            self._button_pressed(button_id=r1, current_time=current_time)
            if sa == "2nd action valid" and r2 in ROCKER_BUTTONS and r2 != r1:
                self._button_pressed(button_id=r2, current_time=current_time)
        elif eb == "released":
            for button_id in list(self._last_pressed_timestamps.keys()):
                self._button_released(button_id=button_id, current_time=current_time)


@dataclass
class PushButtonObserver(ButtonObserver):
    """Button observer for one push button, whose field decodes to "pressed" or "released".

    Any other value of the field (e.g. no change) is no event. By default it is the one button of
    F6-01-01: the field PB and the entity ``"button"``.
    """

    button_field: str = field(default="PB", kw_only=True)
    """ID of the field that tells what happened at the button."""

    button_id: str = field(default=PUSH_BUTTON, kw_only=True)
    """Entity ID of the button."""

    def _observe(self, message: EEPMessage) -> None:
        if self.button_field not in message.decoded:
            return

        pb = message.decoded[self.button_field].value
        current_time = time()

        if pb == "pressed":
            self._button_pressed(button_id=self.button_id, current_time=current_time)
        elif pb == "released":
            self._button_released(button_id=self.button_id, current_time=current_time)


def rocker_factory() -> ObserverFactory:
    """Return an ``ObserverFactory`` that creates a ``RockerObserver``.

    Emits observations of ``Observable.BUTTON_EVENT`` with the button ID (``"a0"``, ``"b1"``, …)
    as ``Observation.entity`` and the event type (``"press_start"``, ``"single_press"``,
    ``"long_press_start"``, ``"long_press_end"``) as the value in ``values``. Simultaneous two-button presses fire two
    separate atomic events with the same timestamp.
    """
    return lambda device, on_observation: RockerObserver(
        device=device, on_observation=on_observation
    )


def push_button_factory(
    *, button_field: str = "PB", entity: str = PUSH_BUTTON
) -> ObserverFactory:
    """Return an ``ObserverFactory`` that creates a ``PushButtonObserver``.

    Emits observations of ``Observable.BUTTON_EVENT`` with ``entity`` as ``Observation.entity``.

    Args:
        button_field: ID of the field that decodes to "pressed" or "released".
        entity: Entity ID of the button. A device with several buttons has one observer for each.
    """
    return lambda device, on_observation: PushButtonObserver(
        device=device,
        on_observation=on_observation,
        button_field=button_field,
        button_id=entity,
    )
