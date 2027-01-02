"""Tests for the messages of D2-20-02 (fan control), as the profile defines them."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def decode(payload: str) -> EEPMessage:
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes.fromhex(payload), SENDER)
    return EEPHandler(EEP_SPECIFICATIONS[EEP("D2-20-02")]).decode(telegram)


@pytest.mark.parametrize("first_byte", ["01", "03", "81", "ff"])
def test_reserved_bits_do_not_hide_a_status_message(first_byte: str):
    """The message type is bit 7 alone; bits 0...6 are reserved."""
    message = decode(first_byte + "450032")

    assert message.message_type is not None
    assert message.message_type.id == 1
    assert message.values[Observable.FAN_SPEED].value == 50


@pytest.mark.parametrize("first_byte", ["00", "02", "80", "fe"])
def test_reserved_bits_do_not_hide_a_control_message(first_byte: str):
    message = decode(first_byte + "3f0032")

    assert message.message_type is not None
    assert message.message_type.id == 0
    assert message.decoded["FS"].value == "50%"
