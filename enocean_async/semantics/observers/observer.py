from __future__ import annotations

from abc import ABC
import asyncio
from dataclasses import dataclass
import logging
from typing import TYPE_CHECKING, Any

from ...address import DeviceAddress
from ..observation import Observation, ObservationCallback

_logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ...eep.message import EEPMessage


@dataclass
class Observer(ABC):
    """An observer represents a specific functionality of a device, such as a button, a temperature sensor, or a motion detector.
    It is responsible for decoding EEP messages related to that functionality and emitting observations accordingly."""

    device_address: DeviceAddress
    on_observation: ObservationCallback | None = None

    def decode(self, message: EEPMessage) -> None:
        """Decode the given EEPMessage according to this observer's logic.

        Only processes messages from the bound device.
        Emits observations via the on_observation callback.
        """
        if message.sender != self.device_address:
            return

        self._decode_impl(message)

    def _decode_impl(self, message: EEPMessage) -> None:
        """Implementation of decode logic. Override in subclasses."""
        raise NotImplementedError("Subclasses must implement the _decode_impl method.")

    def apply_config(self, config: dict[str, Any]) -> None:
        """Take over the config values of the device that this observer depends on.

        Called by the gateway once the device is set up and whenever one of its config values
        changes. The default implementation is a no-op.
        """

    def stop(self) -> None:
        """Release any resources held by this observer (e.g. asyncio tasks).

        Called by the gateway when the owning device is removed or gets another device type,
        and when the gateway stops.
        A stopped gateway can be started again, so an observer has to work again with the
        next telegram it gets.  The default implementation is a no-op; stateful observers
        (e.g. CoverObserver) override it.
        """

    def _emit(self, observation: Observation) -> None:
        """Emit an observation via callback, scheduled on the running event loop."""
        if self.on_observation:
            try:
                asyncio.get_running_loop().call_soon(self.on_observation, observation)
            except RuntimeError:
                _logger.error(
                    "Cannot emit observation: no running event loop. Observation dropped: %s",
                    observation,
                )
