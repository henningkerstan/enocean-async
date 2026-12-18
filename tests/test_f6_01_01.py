"""Tests for F6-01-01 (push button) and the Eltako proximity sensor FNSN55EB."""

import asyncio

from fake_esp3 import FakeESP3Module, install, settle
import pytest

from enocean_async import EEP, EURID, Gateway, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.observers.button import F6_01_01_ButtonObserver

SENDER = EURID("01:02:03:04")
F6_01_01 = EEP("F6-01-01")
HANDLER = EEPHandler(EEP_SPECIFICATIONS[F6_01_01])

PRESSED = 0x10
RELEASED = 0x00
# the profile reads the data byte only, whatever the status byte
STATUS = 0x20

HOLD = 0.02
TIMEOUT = 0.1


def telegram(data: int, status: int = STATUS) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status)


# --- decoding ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "push_button"),
    [
        pytest.param(PRESSED, "pressed", id="pressed"),
        pytest.param(RELEASED, "released", id="released"),
    ],
)
def test_push_button_is_decoded(data: int, push_button: str):
    message = HANDLER.decode(telegram(data))

    assert message.decoded["PB"].value == push_button


@pytest.mark.parametrize("status", [0x20, 0x30], ids=["t21", "t21_and_nu"])
@pytest.mark.parametrize(
    ("data", "push_button"),
    [(PRESSED, "pressed"), (RELEASED, "released")],
    ids=["pressed", "released"],
)
def test_status_byte_does_not_matter(data: int, push_button: str, status: int):
    message = HANDLER.decode(telegram(data, status))

    assert message.decoded["PB"].value == push_button


def test_any_other_data_byte_is_ignored():
    # every data byte but 0x10 and 0x00, among them a rocker's (e.g. 0x30) and a water sensor's (0x11)
    decoded = [
        data
        for data in range(256)
        if data not in (PRESSED, RELEASED)
        and "PB" in HANDLER.decode(telegram(data)).decoded
    ]

    assert decoded == []


# --- button events ------------------------------------------------------------------------


class PushButton:
    """An F6-01-01 push button and the button events its observer emits."""

    def __init__(self) -> None:
        self.observations: list[Observation] = []
        self.observer = F6_01_01_ButtonObserver(
            device_address=SENDER,
            on_observation=self.observations.append,
            _HOLD_THRESHOLD=HOLD,
            _RELEASE_TIMEOUT=TIMEOUT,
        )

    async def receive(self, data: int) -> None:
        self.observer.decode(HANDLER.decode(telegram(data)))
        await asyncio.sleep(0)

    @property
    def events(self) -> list[tuple[str, str]]:
        return [
            (o.entity, o.values[Observable.BUTTON_EVENT]) for o in self.observations
        ]


@pytest.fixture
def push_button():
    push_button = PushButton()
    yield push_button
    push_button.observer.stop()


async def test_short_press_is_a_click(push_button):
    await push_button.receive(PRESSED)
    await push_button.receive(RELEASED)

    assert push_button.events == [("button", "pressed"), ("button", "clicked")]


async def test_long_press_is_held_and_released(push_button):
    await push_button.receive(PRESSED)
    await asyncio.sleep(2 * HOLD)
    await push_button.receive(RELEASED)

    assert push_button.events == [
        ("button", "pressed"),
        ("button", "held"),
        ("button", "released"),
    ]


async def test_release_without_a_press_gives_no_event(push_button):
    await push_button.receive(RELEASED)

    assert push_button.events == []


async def test_rocker_telegram_gives_no_event(push_button):
    await push_button.receive(0x30)

    assert push_button.events == []


def test_profile_has_the_button_and_the_config_entities_of_the_rockers():
    entities = {e.id: e for e in EEP_SPECIFICATIONS[F6_01_01].entities}
    rocker = {e.id: e for e in EEP_SPECIFICATIONS[EEP("F6-02-01")].entities}

    assert set(entities) == {"button", "hold_threshold", "release_timeout"}
    assert entities["button"].observables == frozenset({Observable.BUTTON_EVENT})
    assert entities["hold_threshold"] == rocker["hold_threshold"]
    assert entities["release_timeout"] == rocker["release_timeout"]


# --- Eltako FNSN55EB ----------------------------------------------------------------------


def test_fnsn55eb_is_listed_with_f6_01_01():
    device_type = DEVICE_TYPES["ELTAKO/FNSN55EB"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == F6_01_01


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    yield gateway
    await gateway.stop()


def button_events(gateway: Gateway) -> list[tuple[str, str]]:
    """Collect the button events of the sensor as (entity, event)."""
    events: list[tuple[str, str]] = []
    gateway.add_observation_callback(
        lambda o: (
            events.append((o.entity, o.values[Observable.BUTTON_EVENT]))
            if o.device == SENDER and Observable.BUTTON_EVENT in o.values
            else None
        )
    )
    return events


async def test_hand_in_front_of_an_fnsn55eb_is_a_click(gateway, module):
    """A hand approaches the sensor (0x10) and is removed (0x00) again."""
    events = button_events(gateway)
    gateway.add_device(SENDER, DEVICE_TYPES["ELTAKO/FNSN55EB"])

    module.receive(telegram(PRESSED))
    await settle()
    module.receive(telegram(RELEASED))
    await settle()

    assert events == [("button", "pressed"), ("button", "clicked")]


async def test_fnsn55eb_takes_the_hold_threshold_of_its_config(gateway, module):
    """A hand held in front of the sensor longer than the configured threshold is a hold."""
    events = button_events(gateway)
    gateway.add_device(
        SENDER, DEVICE_TYPES["ELTAKO/FNSN55EB"], config={"hold_threshold": 0.1}
    )

    module.receive(telegram(PRESSED))
    await asyncio.sleep(0.2)
    module.receive(telegram(RELEASED))
    await settle()

    assert events == [("button", "pressed"), ("button", "held"), ("button", "released")]


# --- Eltako F1T55E ------------------------------------------------------------------------

# The telegrams below were captured from an F1T55E-wg. It sends one telegram on press and one
# on release, both with status 0x20, and nothing while the rocker is held.


async def test_captured_short_press_of_an_f1t55e_is_a_click(gateway, module):
    events = button_events(gateway)
    gateway.add_device(SENDER, DEVICE_TYPES["ELTAKO/F1T55E"])

    module.receive(telegram(0x10, 0x20))
    await settle()
    module.receive(telegram(0x00, 0x20))
    await settle()

    assert events == [("button", "pressed"), ("button", "clicked")]


async def test_captured_long_press_of_an_f1t55e_is_held_and_released(gateway, module):
    events = button_events(gateway)
    gateway.add_device(
        SENDER, DEVICE_TYPES["ELTAKO/F1T55E"], config={"hold_threshold": 0.1}
    )

    module.receive(telegram(0x10, 0x20))
    await asyncio.sleep(0.2)
    module.receive(telegram(0x00, 0x20))
    await settle()

    assert events == [("button", "pressed"), ("button", "held"), ("button", "released")]


async def test_push_button_without_hold_threshold_gives_pressed_and_clicked(
    gateway, module
):
    """A hold threshold of 0 means no hold, also for a press longer than the default 0.4 s."""
    events = button_events(gateway)
    gateway.add_device(
        SENDER, DEVICE_TYPES["ELTAKO/F1T55E"], config={"hold_threshold": 0}
    )

    module.receive(telegram(0x10, 0x20))
    await asyncio.sleep(0.5)
    module.receive(telegram(0x00, 0x20))
    await settle()

    assert events == [("button", "pressed"), ("button", "clicked")]


# --- Eltako FNSN55EB, captured from a device on 2026-12-08 --------------------------------

# An FNSN55EB-wg sends 0x10 with status 0x30 when a hand comes within reach and 0x00 with status
# 0x20 when it goes, and nothing while it stays (holds of 2.9 to 3.9 s). Four times a press was
# followed by another press with no release on either of two receivers in between.


async def test_captured_hand_in_front_of_an_fnsn55eb_is_a_click(gateway, module):
    events = button_events(gateway)
    gateway.add_device(SENDER, DEVICE_TYPES["ELTAKO/FNSN55EB"])

    module.receive(telegram(0x10, 0x30))
    await settle()
    module.receive(telegram(0x00, 0x20))
    await settle()

    assert events == [("button", "pressed"), ("button", "clicked")]


async def test_captured_press_after_a_press_of_an_fnsn55eb_releases_it_first(
    gateway, module
):
    """Without a timeout, the second press ends the first, as for a lost release."""
    events = button_events(gateway)
    gateway.add_device(
        SENDER,
        DEVICE_TYPES["ELTAKO/FNSN55EB"],
        config={"hold_threshold": 0.1, "release_timeout": 0},
    )

    module.receive(telegram(0x10, 0x30))
    await asyncio.sleep(0.2)
    module.receive(telegram(0x10, 0x30))
    await settle()

    assert events == [
        ("button", "pressed"),
        ("button", "held"),
        ("button", "released"),
        ("button", "pressed"),
    ]


async def test_a_missed_release_of_an_fnsn55eb_is_ended_by_the_release_timeout(
    gateway, module
):
    """When a user sets a release timeout; its catalog entry has none."""
    events = button_events(gateway)
    gateway.add_device(
        SENDER,
        DEVICE_TYPES["ELTAKO/FNSN55EB"],
        config={"hold_threshold": 0.1, "release_timeout": 0.3},
    )

    module.receive(telegram(0x10, 0x30))
    await asyncio.sleep(0.5)
    await settle()

    assert events == [("button", "pressed"), ("button", "held"), ("button", "released")]
