"""Learn telegram instruction for sender-addressed Eltako devices."""

from dataclasses import dataclass
from typing import ClassVar

from ..action import Action
from ..instruction import Instruction


@dataclass
class SendLearnTelegram(Instruction):
    """Send the learn telegram to a sender-addressed device.

    Can be issued at any time after the device has been registered —
    at initial commissioning, after a device hardware reset, or whenever
    the sender slot needs to be re-taught.

    The gateway bypasses the normal encoder path and sends the fixed
    ``learn_telegram_payload`` bytes from the EEP specification directly as a
    4BS ERP1 telegram with the device's registered sender address.
    """

    action: ClassVar[Action] = Action.SEND_LEARN_TELEGRAM
