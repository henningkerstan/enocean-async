"""Tests for D2-05 (blinds control for position and angle): position and angle values."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.instructions.cover import CoverSetPositionAndAngle

SENDER = EURID("01:02:03:04")
HANDLER = EEPHandler(EEP_SPECIFICATIONS[EEP("D2-05-00")])

REPLY = 4
GO_TO = 1


def decode(pos: int, ang: int, cmd: int = REPLY) -> dict:
    """Values of a telegram with the given raw POS and ANG, channel 1."""
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes([pos, ang, 0x00, cmd]), SENDER)
    message = HANDLER.decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


@pytest.mark.parametrize("percent", [0, 50, 100])
def test_reply_reports_position_and_angle_in_percent(percent: int):
    values = decode(percent, 100 - percent)

    assert values[Observable.POSITION] == percent
    assert values[Observable.ANGLE] == 100 - percent


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(127, id="unknown"),
        pytest.param(101, id="not used, lowest"),
        pytest.param(126, id="not used, highest"),
    ],
)
def test_reply_with_a_position_that_is_no_percentage_gives_no_position(raw: int):
    values = decode(raw, 30)

    assert Observable.POSITION not in values
    assert values[Observable.ANGLE] == 30


def test_reply_with_an_unknown_angle_gives_no_angle():
    """A blind without slats, e.g. a roller shutter, answers with angle 127."""
    values = decode(40, 127)

    assert values[Observable.POSITION] == 40
    assert Observable.ANGLE not in values


def test_go_to_with_do_not_change_gives_no_value():
    values = decode(127, 127, cmd=GO_TO)

    assert Observable.POSITION not in values
    assert Observable.ANGLE not in values


def test_go_to_position_is_encoded_with_do_not_change_for_the_angle():
    instruction = CoverSetPositionAndAngle(position=60)
    encode = EEP_SPECIFICATIONS[EEP("D2-05-00")].encoders[instruction.action]
    message = encode(instruction, None)
    message.sender = SENDER

    telegram = HANDLER.encode(message)

    assert telegram.bitstring_raw_value(1, 7) == 60
    assert telegram.bitstring_raw_value(9, 7) == 127
