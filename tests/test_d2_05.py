"""Tests for D2-05 (blinds control for position and angle): position and angle values."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.instructions.cover import (
    CoverClose,
    CoverOpen,
    CoverSetPositionAndAngle,
)

SENDER = EURID("01:02:03:04")
HANDLER = EEPHandler(EEP_SPECIFICATIONS[EEP("D2-05-00")])

REPLY = 4
GO_TO = 1


def decode(pos: int, ang: int, cmd: int = REPLY) -> dict:
    """Values of a telegram with the given raw POS and ANG, channel 1."""
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes([pos, ang, 0x00, cmd]), SENDER)
    message = HANDLER.decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


@pytest.mark.parametrize(
    ("raw", "position"),
    [
        pytest.param(0, 100, id="up_is_open"),
        pytest.param(30, 70, id="between"),
        pytest.param(100, 0, id="down_is_closed"),
    ],
)
def test_reply_reports_position_as_home_assistant_counts(raw: int, position: int):
    # D2-05 counts 0 % = up (open), Observable.POSITION 100 = open
    assert decode(raw, 0)[Observable.POSITION] == position


@pytest.mark.parametrize("percent", [0, 50, 100])
def test_reply_reports_angle_as_the_device_counts(percent: int):
    assert decode(0, percent)[Observable.ANGLE] == percent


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

    assert values[Observable.POSITION] == 60
    assert Observable.ANGLE not in values


def test_go_to_with_do_not_change_gives_no_value():
    values = decode(127, 127, cmd=GO_TO)

    assert Observable.POSITION not in values
    assert Observable.ANGLE not in values


def test_go_to_position_is_encoded_with_do_not_change_for_the_angle():
    instruction = CoverSetPositionAndAngle(position=60)
    encode = EEP_SPECIFICATIONS[EEP("D2-05-00")].encoders[instruction.action]
    message = encode(instruction, {})
    message.sender = SENDER

    telegram = HANDLER.encode(message)

    # 60 % open is 40 % down on the wire
    assert telegram.bitstring_raw_value(1, 7) == 40
    assert telegram.bitstring_raw_value(9, 7) == 127


@pytest.mark.parametrize(
    ("instruction", "raw"),
    [
        pytest.param(CoverOpen(), 0, id="open_goes_up"),
        pytest.param(CoverClose(), 100, id="close_goes_down"),
    ],
)
def test_open_and_close_are_encoded_as_up_and_down(instruction, raw: int):
    encode = EEP_SPECIFICATIONS[EEP("D2-05-00")].encoders[instruction.action]
    message = encode(instruction, None)
    message.sender = SENDER

    assert HANDLER.encode(message).bitstring_raw_value(1, 7) == raw


@pytest.mark.parametrize("type_", ["00", "01", "02"])
@pytest.mark.parametrize(
    ("config", "instruction", "repo"),
    [
        ({}, CoverSetPositionAndAngle(position=60), 0),
        ("direct", CoverSetPositionAndAngle(position=60), 0),
        ("up_first", CoverSetPositionAndAngle(position=60), 1),
        ("down_first", CoverSetPositionAndAngle(position=60, angle=20), 2),
        # the instruction's own value counts
        ("up_first", CoverSetPositionAndAngle(position=60, repositioning_mode=0), 0),
        ("up_first", CoverSetPositionAndAngle(position=60, repositioning_mode=2), 2),
        # no detour to turn the slats, or to an end position
        ("up_first", CoverSetPositionAndAngle(angle=20), 0),
        ("up_first", CoverOpen(), 0),
        ("down_first", CoverClose(), 0),
    ],
)
def test_repositioning_mode(type_: str, config, instruction, repo: int):
    """The config entity applies unless the instruction has a value of its own."""
    if isinstance(config, str):
        config = {"repositioning_mode": config}
    encode = EEP_SPECIFICATIONS[EEP(f"D2-05-{type_}")].encoders[instruction.action]

    assert encode(instruction, config).raw["REPO"] == repo
