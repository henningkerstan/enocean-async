"""The learning session, during which the gateway teaches devices in."""

import asyncio
from dataclasses import dataclass

from .address import DeviceAddress, SenderAddress


@dataclass
class LearningSession:
    """A learning session, from ``start_learning()`` until it is stopped or times out."""

    sender: SenderAddress
    """The sender of teach-in responses and of devices taught in without a slot of their own."""
    allow_teach_out: bool
    focus_device: DeviceAddress | None
    """The only device whose teach-in is accepted, or ``None`` for every device."""
    deadline: float
    """The ``time.monotonic()`` at which the session times out."""
    timeout_handle: asyncio.TimerHandle | None = None
    """The end of the session when it times out."""
    tick_handle: asyncio.TimerHandle | None = None
    """The next update of the remaining time."""

    def accepts(self, address: DeviceAddress) -> bool:
        """Whether a teach-in from this device is accepted (focused learning)."""
        return self.focus_device is None or address == self.focus_device

    def cancel_timers(self) -> None:
        """Cancel the timeout and the next update of the remaining time."""
        if self.timeout_handle is not None:
            self.timeout_handle.cancel()
            self.timeout_handle = None
        if self.tick_handle is not None:
            self.tick_handle.cancel()
            self.tick_handle = None
