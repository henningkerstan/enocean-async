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


@pytest.mark.parametrize(
    ("payload", "field", "text"),
    [
        ("010f0032", "RS", "Not supported"),
        ("010e0032", "RS", ">350m²"),
        ("01000064", "FS", "100%"),
        ("01000065", "FS", "Reserved"),
        ("010000fd", "FS", "Reserved"),
        ("010000fe", "FS", "Reserved"),
        ("010000ff", "FS", "Not supported"),
        ("01000032", "RSR", "Used"),
        ("01100032", "RSR", "Not used"),
        ("01200032", "RSR", "Reserved"),
        ("01300032", "RSR", "Not supported"),
    ],
)
def test_texts_of_a_status_message(payload: str, field: str, text: str):
    assert decode(payload).decoded[field].value == text


@pytest.mark.parametrize("fan_speed", ["65", "fd", "fe", "ff"])
def test_status_without_a_fan_speed_gives_no_value(fan_speed: str):
    assert Observable.FAN_SPEED not in decode("010000" + fan_speed).values


@pytest.mark.parametrize(
    ("payload", "field", "text"),
    [
        ("000f0032", "RS", "No change"),
        ("00200032", "RSR", "Default"),
        ("00300032", "RSR", "No change"),
        ("000000fd", "FS", "Auto"),
        ("000000fe", "FS", "Default"),
        ("000000ff", "FS", "No change"),
    ],
)
def test_texts_of_a_control_message(payload: str, field: str, text: str):
    assert decode(payload).decoded[field].value == text
