"""Validation of device config values against the valid values of their config entities."""

import asyncio
import logging

from fake_esp3 import FakeESP3Module, install, settle
import pytest

from enocean_async import EEP, EURID, DeviceType, Gateway, Observable
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

DIMMER = EURID("01:23:45:67")
ROCKER = EURID("01:23:45:68")


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    gateway.add_device(DIMMER, DeviceType.generic(EEP("A5-38-08")))
    yield gateway
    await gateway.stop()


# --- set_device_config() ------------------------------------------------------------------


@pytest.mark.parametrize("value", [0, 20, 37.5, 100])
def test_number_in_the_range_is_accepted(gateway, value):
    gateway.set_device_config(DIMMER, "min_brightness", value)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(-1, id="below"),
        pytest.param(100.5, id="above"),
        pytest.param("20", id="text"),
        pytest.param(True, id="bool"),
        pytest.param(None, id="none"),
    ],
)
def test_number_outside_the_range_is_rejected(gateway, value):
    with pytest.raises(ValueError, match="min_brightness"):
        gateway.set_device_config(DIMMER, "min_brightness", value)


def test_option_is_accepted(gateway):
    gateway.set_device_config(DIMMER, "dimming_range", "absolute")


def test_unknown_option_is_rejected(gateway):
    with pytest.raises(ValueError, match="relative, absolute"):
        gateway.set_device_config(DIMMER, "dimming_range", "logarithmic")


def test_value_without_config_entity_is_not_checked(gateway):
    """E.g. a value an integration keeps for itself; the sender slot has its own checks."""
    gateway.set_device_config(DIMMER, "note", "anything")


# --- the thresholds of a rocker: their effect shows whether a value was taken --------------


async def press_for(gateway: Gateway, module: FakeESP3Module, seconds: float) -> list:
    events: list[str] = []
    gateway.add_observation_callback(
        lambda o: (
            events.append(o.values[Observable.BUTTON_EVENT])
            if o.device == ROCKER and Observable.BUTTON_EVENT in o.values
            else None
        )
    )
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x30]), ROCKER, 0x30))
    await asyncio.sleep(seconds)
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x00]), ROCKER, 0x20))
    await settle()
    return events


async def test_rejected_value_leaves_the_config_unchanged(gateway, module):
    gateway.add_device(
        ROCKER, DeviceType.generic(EEP("F6-02-01")), config={"hold_threshold": 0.1}
    )

    with pytest.raises(ValueError):
        gateway.set_device_config(ROCKER, "hold_threshold", 5)

    assert await press_for(gateway, module, 0.2) == ["pressed", "held", "released"]


async def test_invalid_value_given_with_the_device_falls_back_to_the_default(
    gateway, module, caplog
):
    """E.g. a stored config from a version with another valid range: the device is still added."""
    with caplog.at_level(logging.WARNING):
        gateway.add_device(
            ROCKER, DeviceType.generic(EEP("F6-02-01")), config={"hold_threshold": 5}
        )

    assert "hold_threshold" in caplog.text
    # the default of 0.4 s: a press of 0.2 s is a click
    assert await press_for(gateway, module, 0.2) == ["pressed", "clicked"]


async def test_hold_threshold_of_0_is_accepted_and_no_press_is_held(gateway, module):
    gateway.add_device(ROCKER, DeviceType.generic(EEP("F6-02-01")))

    gateway.set_device_config(ROCKER, "hold_threshold", 0)

    # longer than the default of 0.4 s
    assert await press_for(gateway, module, 0.5) == ["pressed", "clicked"]
