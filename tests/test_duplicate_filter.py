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


@pytest.mark.parametrize("release_status", [0x20, 0x21], ids=["original", "repeated"])
def test_second_press_after_a_release_is_no_copy(
    clock: Clock, release_status: int
) -> None:
    duplicates = DuplicateFilter()
    # The times are those of the quickest clicks recorded from a real switch
    assert not duplicates.is_repeated_copy(rps(0x70, 0x30))
    clock.now += 0.1
    assert not duplicates.is_repeated_copy(rps(0x00, release_status))
    clock.now += 0.06
    assert not duplicates.is_repeated_copy(rps(0x70, 0x31))


def test_release_of_the_next_click_is_no_copy(clock: Clock) -> None:
    """The releases of different buttons are the same telegram, too."""
    duplicates = DuplicateFilter()
    for data, status in ((0x70, 0x30), (0x00, 0x20), (0x50, 0x30), (0x00, 0x21)):
        assert not duplicates.is_repeated_copy(rps(data, status))
        clock.now += 0.12


def test_slow_copy_is_recognised_after_the_release(clock: Clock) -> None:
    duplicates = DuplicateFilter()
    assert not duplicates.is_repeated_copy(rps(0x70, 0x30))
    clock.now += 0.1
    assert not duplicates.is_repeated_copy(rps(0x00, 0x20))
    clock.now += 0.02
    assert duplicates.is_repeated_copy(rps(0x70, 0x31))


def test_copies_of_telegrams_in_quick_succession_are_recognised(clock: Clock) -> None:
    duplicates = DuplicateFilter()
    for status in (0x30, 0x31):
        for data in (0x70, 0x50):
            is_copy = duplicates.is_repeated_copy(rps(data, status))
            assert is_copy == (status == 0x31)
            clock.now += 0.04


@pytest.mark.parametrize("second_status", [0x31, 0x32])
def test_copies_of_two_repeaters_without_the_original(
    clock: Clock, second_status: int
) -> None:
    """The gateway hears two repeaters, but not the switch itself."""
    duplicates = DuplicateFilter()
    for data, press_or_release in ((0x70, 0x30), (0x00, 0x20), (0x70, 0x30)):
        assert not duplicates.is_repeated_copy(rps(data, press_or_release | 1))
        clock.now += 0.03
        status = press_or_release | (second_status & 0x0F)
        assert duplicates.is_repeated_copy(rps(data, status))
        clock.now += 0.07


def test_telegram_of_another_sender_does_not_matter(clock: Clock) -> None:
    duplicates = DuplicateFilter()
    duplicates.is_repeated_copy(rps(0x70, 0x30))
    other = ERP1Telegram(
        rorg=RORG.RORG_RPS,
        telegram_data=b"\x00",
        sender=EURID("01:02:03:05"),
        status=0x20,
    )
    clock.now += 0.15
    duplicates.is_repeated_copy(other)
    clock.now += 0.15
    assert duplicates.is_repeated_copy(rps(0x70, 0x31))


def test_the_oldest_received_telegram_is_forgotten_when_the_filter_is_full(
    clock: Clock,
) -> None:
    duplicates = DuplicateFilter()
    for data in range(65):
        duplicates.is_repeated_copy(rps(data, 0x30))

    assert duplicates.is_repeated_copy(rps(1, 0x31))
    assert duplicates.is_repeated_copy(rps(64, 0x31))
    assert not duplicates.is_repeated_copy(rps(0, 0x31))


def test_the_oldest_sent_telegram_is_forgotten_when_the_filter_is_full(
    clock: Clock,
) -> None:
    duplicates = DuplicateFilter()
    for data in range(33):
        duplicates.remember_sent(rps(data, 0x30).to_esp3())

    assert not duplicates.is_own_echo(rps(0, 0x31))
    assert duplicates.is_own_echo(rps(1, 0x31))
    assert duplicates.is_own_echo(rps(32, 0x31))
