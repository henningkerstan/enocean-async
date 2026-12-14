"""SIGNAL telegrams (RORG 0xD0): what a device tells about itself beside the telegrams of its EEP.

A SIGNAL telegram carries a message index (MID) and, depending on it, up to 13 data bytes. It is
not part of any EEP and needs no teach-in.

Reference: EnOcean Alliance, "Signal Telegram", V3.6.
"""

from dataclasses import dataclass
from enum import IntEnum

from ...address import SenderAddress
from .rorg import RORG
from .telegram import ERP1Telegram


class SignalMID(IntEnum):
    """The message indexes the specification defines."""

    SMART_ACK_MAILBOX_EMPTY = 0x01
    SMART_ACK_MAILBOX_DOES_NOT_EXIST = 0x02
    SMART_ACK_RESET = 0x03
    TRIGGER_STATUS_MESSAGE = 0x04
    LAST_UNICAST_MESSAGE_ACKNOWLEDGE = 0x05
    ENERGY_STATUS = 0x06
    REVISION = 0x07
    HEARTBEAT = 0x08
    RX_WINDOW_OPEN = 0x09
    RX_CHANNEL_QUALITY = 0x0A
    DUTY_CYCLE_STATUS = 0x0B
    CONFIGURATION_CHANGED = 0x0C
    HARVESTER_ENERGY_DELIVERY = 0x0D
    TX_MODE_OFF = 0x0E
    TX_MODE_ON = 0x0F
    BACKUP_BATTERY_STATUS = 0x10
    LEARN_MODE_STATUS = 0x11
    PRODUCT_ID = 0x12
    DATE_AND_TIME = 0x13


@dataclass
class SignalMessage:
    """A received SIGNAL telegram: its message index and the data that belongs to it."""

    mid: int
    """The message index; a ``SignalMID`` if the specification defines it."""

    data: bytes
    """The data bytes after the message index; what they mean depends on the message index."""

    sender: SenderAddress | None = None
    """Not part of the message itself. Filled in by ``from_erp1``."""

    @classmethod
    def from_erp1(cls, telegram: ERP1Telegram) -> "SignalMessage":
        """Read a SIGNAL telegram.

        Raises:
            ValueError: If the telegram is no SIGNAL telegram.
        """
        if telegram.rorg != RORG.RORG_SIGNAL:
            raise ValueError(f"Invalid RORG for a SIGNAL telegram: {telegram.rorg}")
        if not telegram.telegram_data:
            raise ValueError("A SIGNAL telegram has at least its message index")

        mid = telegram.telegram_data[0]
        return cls(
            mid=SignalMID(mid) if mid in SignalMID else mid,
            data=bytes(telegram.telegram_data[1:]),
            sender=telegram.sender,
        )
