"""Base class of the observers."""

from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from dataclasses import dataclass
import logging
from typing import TYPE_CHECKING

from ...address import DeviceAddress
from ..instruction import Instruction
from ..observation import Observation, ObservationCallback
from ..types import DeviceConfig

_logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ...eep.message import EEPMessage


@dataclass
class Observer(ABC):
    """Turns the messages of one device into observations of its entities.

    A subclass implements ``_observe()``. An observer usually reports one entity, e.g. a cover or a
    temperature, but may report several, e.g. the buttons of a rocker switch.
    """

    device: DeviceAddress
    """Address of the device whose messages this observer takes."""

    on_observation: ObservationCallback | None = None
    """Called with each observation."""

    def observe(self, message: EEPMessage) -> None:
        """Take a message that was received, and emit the observations that follow from it.

        Called by the gateway for each message of the device. A message of another device is ignored.
        """
        if message.sender != self.device:
            return

        self._observe(message)

    @abstractmethod
    def _observe(self, message: EEPMessage) -> None:
        """Emit the observations that follow from a message of the device."""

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

    def apply_config(self, config: DeviceConfig) -> None:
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
