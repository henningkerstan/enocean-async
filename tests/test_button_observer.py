"""Timing of the button events of an F6-02-01 rocker switch: press_start, single_press,
long_press_start and long_press_end."""

import asyncio
import time

from fake_esp3 import FakeESP3Module, settle
import pytest

from enocean_async import EEP, EURID, DeviceType, Gateway, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.observers.button import RockerObserver

SENDER = EURID("01:02:03:04")
HANDLER = EEPHandler(EEP_SPECIFICATIONS[EEP("F6-02-01")])

HOLD = 0.02
TIMEOUT = 0.1


class Rocker:
    """An F6-02-01 rocker switch and the button events its observer emits."""

    def __init__(self, hold: float = HOLD, timeout: float = TIMEOUT) -> None:
        self.observations: list[Observation] = []
        self.observer = RockerObserver(
            device=SENDER,
            on_observation=self.observations.append,
            _hold_threshold=hold,
            _release_timeout=timeout,
        )

    async def press(self) -> None:
        """Press button a0 (data 0x30, T21 and NU set)."""
        await self.receive(0x30, 0x30)

    async def release(self) -> None:
        """Release (data 0x00, only T21 set)."""
        await self.receive(0x00, 0x20)

    async def press_three_or_four(self) -> None:
        """A U-message: 3 or 4 buttons pressed (R1 = 3, EB = 1; NU not set)."""
        await self.receive(0x70, 0x20)

    async def receive(self, data: int, status: int) -> None:
        telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status)
        self.observer.observe(HANDLER.decode(telegram))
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

    assert rocker.events == ["press_start", "single_press"]


async def test_pressed_u_message_tells_no_button(rocker):
    # R1 = 3 would be b0 in an N-message
    await rocker.press_three_or_four()
    await rocker.release()

    assert rocker.events == []


@pytest.mark.parametrize("r1", [4, 5, 6, 7])
async def test_rocker_value_of_no_f6_02_button_is_no_press(rocker, r1: int):
    # R1 has 3 bits; F6-02 names buttons only for 0 to 3. EB and NU set
    await rocker.receive((r1 << 5) | 0x10, 0x30)
    await rocker.release()

    assert rocker.events == []


@pytest.mark.parametrize("r2", [4, 5, 6, 7])
async def test_second_action_of_no_f6_02_button_adds_no_press(rocker, r2: int):
    # a0 pressed, with a second action that names no F6-02 button
    await rocker.receive(0x30 | (r2 << 1) | 0x01, 0x30)
    await rocker.release()

    assert [(o.entity, e) for o, e in zip(rocker.observations, rocker.events)] == [
        ("a0", "press_start"),
        ("a0", "single_press"),
    ]


async def test_f6_03_rocker_has_buttons_c_and_d():
    handler = EEPHandler(EEP_SPECIFICATIONS[EEP("F6-03-01")])
    observations: list[Observation] = []
    observer = EEP_SPECIFICATIONS[EEP("F6-03-01")].observer_factories[0](
        SENDER, observations.append
    )
    # R1 = 5 (c0), EB set; NU set
    observer.observe(
        handler.decode(ERP1Telegram(RORG.RORG_RPS, bytes([0xB0]), SENDER, 0x30))
    )
    await asyncio.sleep(0)
    observer.stop()

    assert [(o.entity, o.values[Observable.BUTTON_EVENT]) for o in observations] == [
        ("c0", "press_start")
    ]


async def test_pressed_u_message_during_a_press_adds_no_button(rocker):
    await rocker.press()
    await rocker.press_three_or_four()
    await rocker.release()

    assert [(o.entity, e) for o, e in zip(rocker.observations, rocker.events)] == [
        ("a0", "press_start"),
        ("a0", "single_press"),
    ]


async def test_long_press_is_held_and_released(rocker):
    await rocker.press()
    await asyncio.sleep(2 * HOLD)
    await rocker.release()

    assert rocker.events == ["press_start", "long_press_start", "long_press_end"]


async def test_button_is_released_after_the_timeout(rocker):
    await rocker.press()
    await asyncio.sleep(HOLD + TIMEOUT + 0.05)

    assert rocker.events == ["press_start", "long_press_start", "long_press_end"]


async def test_release_timeout_counts_from_the_hold():
    rocker = Rocker(hold=0.1, timeout=0.1)
    try:
        await rocker.press()
        await asyncio.sleep(0.15)
        assert rocker.events == ["press_start", "long_press_start"]
    finally:
        rocker.observer.stop()


async def test_release_timeout_shorter_than_the_hold_threshold_releases_only_a_hold():
    """Counted from the press, the timeout would release the button before it is held."""
    rocker = Rocker(hold=0.2, timeout=0.1)
    try:
        await rocker.press()
        await asyncio.sleep(0.15)
        assert rocker.events == ["press_start"]

        await asyncio.sleep(0.25)
        assert rocker.events == ["press_start", "long_press_start", "long_press_end"]
    finally:
        rocker.observer.stop()


async def test_without_timeout_the_button_waits_for_its_release_telegram():
    """A release_timeout of 0, e.g. for a contact that stays closed: no release by timer."""
    rocker = Rocker()
    rocker.observer.apply_config({"release_timeout": 0})
    try:
        await rocker.press()
        await asyncio.sleep(TIMEOUT + HOLD)
        assert rocker.events == ["press_start", "long_press_start"]

        await rocker.release()
        assert rocker.events == ["press_start", "long_press_start", "long_press_end"]
    finally:
        rocker.observer.stop()


async def test_release_telegram_after_the_timeout_releases_no_more(rocker):
    await rocker.press()
    await asyncio.sleep(TIMEOUT + HOLD)
    await rocker.release()

    assert rocker.events == ["press_start", "long_press_start", "long_press_end"]


async def test_press_after_the_timeout_is_only_a_press(rocker):
    await rocker.press()
    await asyncio.sleep(TIMEOUT + HOLD)
    await rocker.press()

    assert rocker.events == [
        "press_start",
        "long_press_start",
        "long_press_end",
        "press_start",
    ]


async def test_press_after_a_lost_release_telegram_releases_first(rocker):
    """Before the timeout: the release of a held button got lost, the next press releases it."""
    await rocker.press()
    await asyncio.sleep(2 * HOLD)
    await rocker.press()

    assert rocker.events == [
        "press_start",
        "long_press_start",
        "long_press_end",
        "press_start",
    ]


async def test_release_while_the_loop_was_busy_is_a_click(rocker):
    """The release comes after the hold threshold, but before the hold timer could fire."""
    await rocker.press()
    time.sleep(2 * HOLD)  # blocks the event loop: the hold timer cannot fire
    await rocker.release()

    assert rocker.events == ["press_start", "single_press"]


# --- stop ---------------------------------------------------------------------------------


async def test_stop_ends_the_timers(rocker):
    """Neither the hold timer nor the release timeout reports after stop()."""
    await rocker.press()
    await asyncio.sleep(2 * HOLD)
    rocker.observer.stop()
    await asyncio.sleep(TIMEOUT + HOLD)

    assert rocker.events == ["press_start", "long_press_start"]


async def test_stop_cancels_the_hold_timer(rocker):
    await rocker.press()
    timers = list(rocker.observer._hold_timers.values())

    rocker.observer.stop()

    assert len(timers) == 1
    assert all(timer.cancelled() for timer in timers)


async def test_stop_cancels_the_release_timer(rocker):
    await rocker.press()
    await asyncio.sleep(HOLD + 0.01)
    timers = list(rocker.observer._release_timers.values())

    rocker.observer.stop()

    assert len(timers) == 1
    assert all(timer.cancelled() for timer in timers)


async def test_stop_forgets_a_pressed_button(rocker):
    """After stop() the observer starts anew: the release of an earlier press is no click."""
    await rocker.press()
    rocker.observer.stop()
    await rocker.release()

    assert rocker.events == ["press_start"]


async def test_stop_forgets_a_held_button(rocker):
    """After stop() the next press does not release what was held before."""
    await rocker.press()
    await asyncio.sleep(2 * HOLD)
    rocker.observer.stop()
    await rocker.press()

    assert rocker.events == ["press_start", "long_press_start", "press_start"]


# --- a hold threshold of 0: no hold ---------------------------------------------------------


async def test_press_without_hold_threshold_is_neither_held_nor_timed_out_but_clicked():
    """Pressed longer than the release timeout: with no hold, there is nothing for it to end."""
    rocker = Rocker(hold=0, timeout=TIMEOUT)
    await rocker.press()
    await asyncio.sleep(TIMEOUT * 2)
    await rocker.release()

    assert rocker.events == ["press_start", "single_press"]
    assert rocker.observer._release_timers == {}


async def test_switch_without_hold_and_timeout_reports_only_its_presses():
    """A switch that stays where it is put and sends no release: one press_start per switching."""
    rocker = Rocker(hold=0, timeout=0)
    await rocker.press()
    await asyncio.sleep(HOLD * 3)
    await rocker.press()
    await asyncio.sleep(HOLD * 3)

    assert rocker.events == ["press_start", "press_start"]
    assert rocker.observer._hold_timers == {}
    assert rocker.observer._release_timers == {}


# --- thresholds from the device config ----------------------------------------------------


def test_thresholds_are_taken_from_the_config():
    observer = RockerObserver(device=SENDER)

    observer.apply_config({"hold_threshold": 0.8, "release_timeout": 10})

    assert observer._hold_threshold == 0.8
    assert observer._release_timeout == 10.0


def test_thresholds_keep_their_defaults_without_config():
    observer = RockerObserver(device=SENDER)

    observer.apply_config({"sender_slot": "auto"})

    assert observer._hold_threshold == 0.5
    assert observer._release_timeout == 10.0


def test_rocker_has_config_entities_for_the_thresholds():
    entities = {e.id: e for e in EEP_SPECIFICATIONS[EEP("F6-02-01")].entities}

    assert entities["hold_threshold"].config_spec.default == 0.5
    assert entities["hold_threshold"].config_spec.unit == "s"
    assert entities["release_timeout"].config_spec.default == 10.0
    assert entities["release_timeout"].config_spec.unit == "s"


def button_events(gateway: Gateway) -> list[str]:
    """Return the list the button events of the rocker are added to from now on."""
    events: list[str] = []
    gateway.add_observation_callback(
        lambda o: (
            events.append(o.values[Observable.BUTTON_EVENT])
            if o.device == SENDER and Observable.BUTTON_EVENT in o.values
            else None
        )
    )
    return events


async def long_press(gateway: Gateway, module: FakeESP3Module, seconds: float) -> list:
    """Press a0 of the rocker for some seconds; return its button events."""
    events = button_events(gateway)
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x30]), SENDER, 0x30))
    await asyncio.sleep(seconds)
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x00]), SENDER, 0x20))
    await settle()
    return events


async def test_gateway_uses_the_default_hold_threshold(gateway, module):
    gateway.add_device(SENDER, DeviceType.generic(EEP("F6-02-01")))

    assert await long_press(gateway, module, 0.2) == ["press_start", "single_press"]


async def test_gateway_applies_the_hold_threshold_given_with_the_device(
    gateway, module
):
    gateway.add_device(
        SENDER, DeviceType.generic(EEP("F6-02-01")), config={"hold_threshold": 0.1}
    )

    assert await long_press(gateway, module, 0.2) == [
        "press_start",
        "long_press_start",
        "long_press_end",
    ]


async def test_gateway_applies_a_changed_hold_threshold(gateway, module):
    gateway.add_device(SENDER, DeviceType.generic(EEP("F6-02-01")))

    gateway.set_device_config(SENDER, "hold_threshold", 0.1)

    assert await long_press(gateway, module, 0.2) == [
        "press_start",
        "long_press_start",
        "long_press_end",
    ]


# --- the gateway stops and starts again ---------------------------------------------------


async def test_stopped_gateway_reports_nothing_for_a_pressed_button(gateway, module):
    """The timers of a button that is pressed end with the gateway."""
    gateway.add_device(
        SENDER, DeviceType.generic(EEP("F6-02-01")), config={"hold_threshold": 0.1}
    )
    events = button_events(gateway)
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x30]), SENDER, 0x30))
    await settle()

    await gateway.stop()
    await asyncio.sleep(0.2)

    assert events == ["press_start"]


async def test_pressed_button_reports_nothing_while_the_gateway_stops(
    gateway, module, monkeypatch
):
    """The timers end when stop() begins, not only when the port is released."""
    gateway.add_device(
        SENDER, DeviceType.generic(EEP("F6-02-01")), config={"hold_threshold": 0.1}
    )
    events = button_events(gateway)
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x30]), SENDER, 0x30))
    await settle()

    async def wait_closed() -> None:
        await asyncio.sleep(0.3)

    monkeypatch.setattr(module, "wait_closed", wait_closed)
    stopping = asyncio.create_task(gateway.stop())
    await asyncio.sleep(0.2)

    assert events == ["press_start"]
    await stopping


async def test_press_while_the_gateway_stops_reports_no_hold(gateway, module):
    """A telegram that is handled while stop() waits for the port starts no timer that outlives it."""
    gateway.add_device(
        SENDER, DeviceType.generic(EEP("F6-02-01")), config={"hold_threshold": 0.1}
    )
    events = button_events(gateway)
    press = ERP1Telegram(RORG.RORG_RPS, bytes([0x30]), SENDER, 0x30)
    asyncio.get_running_loop().call_soon(module.receive, press)

    await gateway.stop()
    await asyncio.sleep(0.2)

    assert events == ["press_start"]


async def test_button_pressed_before_a_restart_is_forgotten(gateway, module):
    """a0 is pressed when the gateway stops; after the restart a tap on b0 is only that."""
    gateway.add_device(SENDER, DeviceType.generic(EEP("F6-02-01")))
    events = button_events(gateway)
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x30]), SENDER, 0x30))
    await settle()

    await gateway.stop()
    await gateway.start(auto_reconnect=False)
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x70]), SENDER, 0x30))
    await settle()
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x00]), SENDER, 0x20))
    await settle()

    assert events == ["press_start", "press_start", "single_press"]


async def test_gateway_reports_button_events_again_after_a_restart(gateway, module):
    gateway.add_device(
        SENDER, DeviceType.generic(EEP("F6-02-01")), config={"hold_threshold": 0.1}
    )

    await gateway.stop()
    await gateway.start(auto_reconnect=False)

    assert await long_press(gateway, module, 0.2) == [
        "press_start",
        "long_press_start",
        "long_press_end",
    ]
