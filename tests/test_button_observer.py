"""Timing of button events (pressed, clicked, held, released) for an F6-02-01 rocker switch."""

import asyncio
import time

from fake_esp3 import FakeESP3Module, install, settle
import pytest

from enocean_async import EEP, EURID, DeviceType, Gateway, Observable, Observation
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


async def test_without_timeout_the_button_waits_for_its_release_telegram():
    """A release_timeout of 0, e.g. for a contact that stays closed: no release by timer."""
    rocker = Rocker()
    rocker.observer.apply_config({"release_timeout": 0})
    try:
        await rocker.press()
        await asyncio.sleep(TIMEOUT + HOLD)
        assert rocker.events == ["pressed", "held"]

        await rocker.release()
        assert rocker.events == ["pressed", "held", "released"]
    finally:
        rocker.observer.stop()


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


# --- thresholds from the device config ----------------------------------------------------


def test_thresholds_are_taken_from_the_config():
    observer = F6_02_01_02_ButtonObserver(device_address=SENDER)

    observer.apply_config({"hold_threshold": 0.8, "release_timeout": 10})

    assert observer._HOLD_THRESHOLD == 0.8
    assert observer._RELEASE_TIMEOUT == 10.0


def test_thresholds_keep_their_defaults_without_config():
    observer = F6_02_01_02_ButtonObserver(device_address=SENDER)

    observer.apply_config({"sender_slot": "auto"})

    assert observer._HOLD_THRESHOLD == 0.4
    assert observer._RELEASE_TIMEOUT == 10.0


def test_rocker_has_config_entities_for_the_thresholds():
    entities = {e.id: e for e in EEP_SPECIFICATIONS[EEP("F6-02-01")].entities}

    assert entities["hold_threshold"].config_spec.default == 0.4
    assert entities["hold_threshold"].config_spec.unit == "s"
    assert entities["release_timeout"].config_spec.default == 10.0
    assert entities["release_timeout"].config_spec.unit == "s"


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    yield gateway
    await gateway.stop()


async def long_press(gateway: Gateway, module: FakeESP3Module, seconds: float) -> list:
    """Press a0 of the rocker for some seconds; return its button events."""
    events: list[str] = []
    gateway.add_observation_callback(
        lambda o: (
            events.append(o.values[Observable.BUTTON_EVENT])
            if o.device == SENDER and Observable.BUTTON_EVENT in o.values
            else None
        )
    )
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x30]), SENDER, 0x30))
    await asyncio.sleep(seconds)
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x00]), SENDER, 0x20))
    await settle()
    return events


async def test_gateway_uses_the_default_hold_threshold(gateway, module):
    gateway.add_device(SENDER, DeviceType.generic(EEP("F6-02-01")))

    assert await long_press(gateway, module, 0.2) == ["pressed", "clicked"]


async def test_gateway_applies_the_hold_threshold_given_with_the_device(
    gateway, module
):
    gateway.add_device(
        SENDER, DeviceType.generic(EEP("F6-02-01")), config={"hold_threshold": 0.1}
    )

    assert await long_press(gateway, module, 0.2) == ["pressed", "held", "released"]


async def test_gateway_applies_a_changed_hold_threshold(gateway, module):
    gateway.add_device(SENDER, DeviceType.generic(EEP("F6-02-01")))

    gateway.set_device_config(SENDER, "hold_threshold", 0.1)

    assert await long_press(gateway, module, 0.2) == ["pressed", "held", "released"]
