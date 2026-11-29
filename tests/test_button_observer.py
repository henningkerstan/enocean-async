"""Timing of button events (pressed, clicked, held, released) for an F6-02-01 rocker switch."""

import asyncio
import time

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.observers.button import F6_02_01_02_ButtonObserver

SENDER = EURID("01:02:03:04")
HANDLER = EEPHandler(EEP_SPECIFICATIONS[EEP("F6-02-01")])

HOLD = 0.02
TIMEOUT = 0.1


class Rocker:
    """An F6-02-01 rocker switch and the button events its observer emits."""

    def __init__(self) -> None:
        self.observations: list[Observation] = []
        self.observer = F6_02_01_02_ButtonObserver(
            device_address=SENDER,
            on_observation=self.observations.append,
            _HOLD_THRESHOLD=HOLD,
            _RELEASE_TIMEOUT=TIMEOUT,
        )

    async def press(self) -> None:
        """Press button a0 (data 0x30, T21 and NU set)."""
        await self.__receive(0x30, 0x30)

    async def release(self) -> None:
        """Release (data 0x00, only T21 set)."""
        await self.__receive(0x00, 0x20)

    async def __receive(self, data: int, status: int) -> None:
        telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status)
        self.observer.decode(HANDLER.decode(telegram))
        await asyncio.sleep(0)

    @property
    def events(self) -> list[str]:
        return [o.values[Observable.BUTTON_EVENT] for o in self.observations]


@pytest.fixture
def rocker():
    rocker = Rocker()
    yield rocker
    rocker.observer.stop()


async def test_short_press_is_a_click(rocker):
    await rocker.press()
    await rocker.release()

    assert rocker.events == ["pressed", "clicked"]


async def test_long_press_is_held_and_released(rocker):
    await rocker.press()
    await asyncio.sleep(2 * HOLD)
    await rocker.release()

    assert rocker.events == ["pressed", "held", "released"]


async def test_button_is_released_after_the_timeout(rocker):
    await rocker.press()
    await asyncio.sleep(TIMEOUT + HOLD)

    assert rocker.events == ["pressed", "held", "released"]


async def test_release_telegram_after_the_timeout_releases_no_more(rocker):
    await rocker.press()
    await asyncio.sleep(TIMEOUT + HOLD)
    await rocker.release()

    assert rocker.events == ["pressed", "held", "released"]


async def test_press_after_the_timeout_is_only_a_press(rocker):
    await rocker.press()
    await asyncio.sleep(TIMEOUT + HOLD)
    await rocker.press()

    assert rocker.events == ["pressed", "held", "released", "pressed"]


async def test_press_after_a_lost_release_telegram_releases_first(rocker):
    """Before the timeout: the release of a held button got lost, the next press releases it."""
    await rocker.press()
    await asyncio.sleep(2 * HOLD)
    await rocker.press()

    assert rocker.events == ["pressed", "held", "released", "pressed"]


async def test_release_while_the_loop_was_busy_is_a_click(rocker):
    """The release comes after the hold threshold, but before the hold timer could fire."""
    await rocker.press()
    time.sleep(2 * HOLD)  # blocks the event loop: the hold timer cannot fire
    await rocker.release()

    assert rocker.events == ["pressed", "clicked"]
