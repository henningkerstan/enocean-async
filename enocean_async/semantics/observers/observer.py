"""Base class of the observers."""

from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from dataclasses import dataclass
import logging
from typing import TYPE_CHECKING, Any

from ...address import DeviceAddress
from ..instruction import Instruction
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

    @abstractmethod
    def _decode_impl(self, message: EEPMessage) -> None:
        """Implementation of decode logic, for a message of the bound device."""

    def notify_instruction(self, instruction: Instruction) -> None:
        """Take note of an instruction that is about to be sent to the device.

        A device may answer before the gateway knows that the instruction was sent, so an observer
        that needs the instruction to understand the answer has to know it before. An observation
        tells what the device reported: an observer must not emit one just because of an instruction.

        Called by the gateway for each instruction it sends, whichever entity it is for. Not called
        for an instruction that is kept as the answer to the device's next telegram
        (``EEPSpecification.listens_only_after_sending``). The default implementation is a no-op.
        """

    def notify_instruction_result(self, instruction: Instruction, sent: bool) -> None:
        """Take note of whether the instruction given to ``notify_instruction()`` was sent.

        ``sent`` is False if sending failed or the module refused the telegram: the device then
        did not get the instruction. The default implementation is a no-op.
        """

    def apply_config(self, config: dict[str, Any]) -> None:
        """Take over the config values of the device that this observer depends on.

        Called by the gateway once the device is set up and whenever one of its config values
        changes. The default implementation is a no-op.
        """

    def stop(self) -> None:
        """Release any resources held by this observer (e.g. timer handles).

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
