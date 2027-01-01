"""Tests for D2-05 (blinds control for position and angle): position and angle values."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.instructions.cover import (
    CloseCover,
    CoverAlarmAction,
    CoverLockMode,
    CoverRepositioningMode,
    OpenCover,
    SetCoverParameters,
    SetCoverPositionAndAngle,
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
    instruction = SetCoverPositionAndAngle(position=60)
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
        pytest.param(OpenCover(), 0, id="open_goes_up"),
        pytest.param(CloseCover(), 100, id="close_goes_down"),
    ],
)
def test_open_and_close_are_encoded_as_up_and_down(instruction, raw: int):
    encode = EEP_SPECIFICATIONS[EEP("D2-05-00")].encoders[instruction.action]
    message = encode(instruction, {})
    message.sender = SENDER

    assert HANDLER.encode(message).bitstring_raw_value(1, 7) == raw


@pytest.mark.parametrize(
    ("instruction", "offset", "raw"),
    [
        (SetCoverPositionAndAngle(repositioning_mode=mode), 17, raw)
        for mode, raw in [
            (CoverRepositioningMode.DIRECT, 0),
            (CoverRepositioningMode.UP_FIRST, 1),
            (CoverRepositioningMode.DOWN_FIRST, 2),
        ]
    ]
    + [
        (SetCoverPositionAndAngle(lock_mode=mode), 21, raw)
        for mode, raw in [
            (CoverLockMode.NO_CHANGE, 0),
            (CoverLockMode.BLOCKAGE, 1),
            (CoverLockMode.ALARM, 2),
            (CoverLockMode.UNBLOCK, 7),
        ]
    ]
    + [
        (SetCoverParameters(alarm_action=action), 29, raw)
        for action, raw in [
            (CoverAlarmAction.NO_ACTION, 0),
            (CoverAlarmAction.STOP, 1),
            (CoverAlarmAction.GO_UP, 2),
            (CoverAlarmAction.GO_DOWN, 3),
            (CoverAlarmAction.NO_CHANGE, 7),
        ]
    ],
)
def test_modes_are_sent_as_the_numbers_of_the_profile(instruction, offset, raw: int):
    encode = EEP_SPECIFICATIONS[EEP("D2-05-00")].encoders[instruction.action]
    message = encode(instruction, {})
    message.sender = SENDER

    assert HANDLER.encode(message).bitstring_raw_value(offset, 3) == raw
