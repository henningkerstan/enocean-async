"""What an Eltako actuator answers to a learn telegram.

An actuator in learn mode that has learned the sender of a learn telegram (``Gateway.teach_in()``)
answers from its own address:

- **Acknowledgement**, 4BS: DB3..DB1 are the lower 24 bits of the sender it learned, DB0 is
  ``0x08``. It is a 4BS data telegram, so it arrives with ESP2 and ESP3 modules.
- **Teach-in status**, MSC (RORG D1), Eltako (manufacturer ``0x00D``), type ``0xFE``:
  ``03 04 00`` "ID learned", ``FC 01 00`` "teach-in not accepted". ``03 03 01`` (learn mode open)
  and ``03 03 00`` (closed) are no answer to a teach-in. A stock Eltako FAM-USB speaking ESP2
  does not pass MSC telegrams, so these arrive with ESP3 modules only.

Sources: FHEM's EnOcean module (``10_EnOcean.pm``), which takes a 4BS telegram of the actuator
whose DB3..DB1 match its sender as the acknowledgement, names it "ID2, ID1, ID0, 0x08" for the
Eltako FUD61, and reads the teach-in status as above; and telegrams captured from Eltako devices
(learn mode open and closed, ID learned), relays and dimmers only; whether the shutters
acknowledge is not known. "teach-in not accepted" is FHEM's reading only.
"""

from enum import StrEnum

from ...address import SenderAddress
from ...eep.manufacturer import Manufacturer
from .rorg import RORG
from .telegram import ERP1Telegram

_ACKNOWLEDGEMENT_DB0 = 0x08
_TEACH_IN_STATUS = 0xFE
_ID_LEARNED = bytes([0x03, 0x04, 0x00])
_NOT_ACCEPTED = bytes([0xFC, 0x01, 0x00])


class GatewayTeachInResult(StrEnum):
    """What came of a teach-in sent with ``Gateway.teach_in()``."""

    ACKNOWLEDGED = "acknowledged"
    """The device answered that it learned the sender."""

    REJECTED = "rejected"
    """The device answered that it did not accept the teach-in (MSC status, ESP3 modules only)."""

    NO_ANSWER = "no_answer"
    """No answer came in time: the device was not in learn mode, was out of range, or its answer
    was lost. Also when the gateway stopped or the device was removed while waiting."""

    SENT = "sent"
    """The learn telegram was sent; the device's profile has no answer to wait for
    (``EEPSpecification.acknowledges_teach_in`` is False)."""

    NOT_SENT = "not_sent"
    """The module answered the learn telegram with an error, e.g. for a sender it cannot send
    with: nothing reached the device."""


def teach_in_answer(
    telegram: ERP1Telegram, sender: SenderAddress
) -> GatewayTeachInResult | None:
    """The answer of an Eltako actuator to a learn telegram from *sender*, or ``None`` if
    *telegram* is none.

    The caller checks that *telegram* comes from the device that was taught in.
    """
    data = telegram.telegram_data
    if telegram.rorg == RORG.RORG_4BS:
        learned = int(sender).to_bytes(4, "big")[1:]
        if len(data) == 4 and data[3] == _ACKNOWLEDGEMENT_DB0 and data[:3] == learned:
            return GatewayTeachInResult.ACKNOWLEDGED
        return None
    if telegram.rorg == RORG.RORG_MSC and len(data) >= 6:
        manufacturer = (data[0] << 4) | (data[1] >> 4)
        if manufacturer != Manufacturer.ELTAKO.id or data[2] != _TEACH_IN_STATUS:
            return None
        if data[3:6] == _ID_LEARNED:
            return GatewayTeachInResult.ACKNOWLEDGED
        if data[3:6] == _NOT_ACCEPTED:
            return GatewayTeachInResult.REJECTED
    return None
