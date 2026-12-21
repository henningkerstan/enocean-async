"""DuplicateFilter: own telegrams echoed by a repeater, and repeated copies of received ones.

The gateway's handling of both is tested in test_gateway_esp2.py; this tests the time and size
bounds of the filter.
"""

import pytest

from enocean_async import EURID
from enocean_async.protocol.erp1 import duplicate_filter
from enocean_async.protocol.erp1.duplicate_filter import DuplicateFilter
from enocean_async.protocol.erp1.telegram import RORG, ERP1Telegram

SENDER = EURID("01:02:03:04")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(duplicate_filter.time, "monotonic", clock)
    return clock


def rps(data: int, status: int) -> ERP1Telegram:
    return ERP1Telegram(
        rorg=RORG.RORG_RPS, telegram_data=bytes([data]), sender=SENDER, status=status
    )


def test_own_telegram_is_an_echo_for_2_seconds(clock: Clock) -> None:
    duplicates = DuplicateFilter()
    duplicates.remember_sent(rps(0x70, 0x30).to_esp3())

    clock.now += 1.9
    assert duplicates.is_own_echo(rps(0x70, 0x31))
    assert not duplicates.is_own_echo(rps(0x50, 0x31))
    clock.now += 0.2
    assert not duplicates.is_own_echo(rps(0x70, 0x31))


def test_repeated_copy_is_recognised_for_2_seconds(clock: Clock) -> None:
    duplicates = DuplicateFilter()
    assert not duplicates.is_repeated_copy(rps(0x70, 0x30))

    clock.now += 1.9
    assert duplicates.is_repeated_copy(rps(0x70, 0x31))
    assert duplicates.is_repeated_copy(rps(0x70, 0x32))
    clock.now += 0.2
    assert not duplicates.is_repeated_copy(rps(0x70, 0x31))


@pytest.mark.parametrize("status", [0x30, 0x3F], ids=["original", "not_to_be_repeated"])
def test_an_original_is_never_a_copy(clock: Clock, status: int) -> None:
    duplicates = DuplicateFilter()
    assert not duplicates.is_repeated_copy(rps(0x70, status))
    assert not duplicates.is_repeated_copy(rps(0x70, status))


def test_repeated_telegram_without_its_original_is_no_copy(clock: Clock) -> None:
    assert not DuplicateFilter().is_repeated_copy(rps(0x70, 0x31))


def test_the_oldest_received_telegram_is_forgotten_when_the_filter_is_full(
    clock: Clock,
) -> None:
    duplicates = DuplicateFilter()
    for data in range(65):
        duplicates.is_repeated_copy(rps(data, 0x30))

    assert not duplicates.is_repeated_copy(rps(0, 0x31))
    assert duplicates.is_repeated_copy(rps(1, 0x31))
    assert duplicates.is_repeated_copy(rps(64, 0x31))


def test_the_oldest_sent_telegram_is_forgotten_when_the_filter_is_full(
    clock: Clock,
) -> None:
    duplicates = DuplicateFilter()
    for data in range(33):
        duplicates.remember_sent(rps(data, 0x30).to_esp3())

    assert not duplicates.is_own_echo(rps(0, 0x31))
    assert duplicates.is_own_echo(rps(1, 0x31))
    assert duplicates.is_own_echo(rps(32, 0x31))
