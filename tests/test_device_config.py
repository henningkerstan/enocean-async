"""Validation of device config values against the valid values of their config entities."""

import asyncio
import logging

from fake_esp3 import FakeESP3Module, settle
import pytest

from enocean_async import EEP, EURID, DeviceType, Gateway, Observable
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

DIMMER = EURID("01:23:45:67")
ROCKER = EURID("01:23:45:68")


@pytest.fixture
def gateway(gateway: Gateway) -> Gateway:
    """The shared gateway, with the dimmer."""
    gateway.add_device(DIMMER, DeviceType.generic(EEP("A5-38-08")))
    return gateway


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


def test_config_can_be_set_with_parameter_names(gateway):
    gateway.set_device_config(address=DIMMER, entity="min_brightness", value=20)
    gateway.set_gateway_config(entity="learning_timeout", value="30")
    assert gateway._Gateway__devices[DIMMER].config["min_brightness"] == 20
    assert gateway.config["learning_timeout"] == "30"


def test_unknown_option_is_rejected(gateway):
    with pytest.raises(ValueError, match="relative, absolute"):
        gateway.set_device_config(DIMMER, "dimming_range", "logarithmic")


@pytest.mark.parametrize(
    "entity_id",
    [
        pytest.param("note", id="unknown"),
        pytest.param("light", id="not_a_config_entity"),
        pytest.param("hold_threshold", id="config_entity_of_another_profile"),
    ],
)
def test_key_that_is_no_config_entity_of_the_device_is_rejected(gateway, entity_id):
    with pytest.raises(ValueError, match=f"no config entity '{entity_id}'"):
        gateway.set_device_config(DIMMER, entity_id, 1)

    assert entity_id not in gateway._Gateway__devices[DIMMER].config


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("abc", id="text"),
        pytest.param(5, id="number"),
        pytest.param("128", id="beyond_the_offsets"),
        pytest.param(None, id="none"),
    ],
)
def test_sender_slot_that_is_no_choice_is_rejected(gateway, value):
    gateway.set_device_config(DIMMER, "sender_slot", "5")

    with pytest.raises(ValueError, match="sender_slot"):
        gateway.set_device_config(DIMMER, "sender_slot", value)

    device = gateway._Gateway__devices[DIMMER]
    assert device.config["sender_slot"] == "5"
    assert int(device.sender) - int(gateway.base_id) == 5


def test_message_for_a_wrong_sender_slot_names_only_a_few_choices(gateway):
    with pytest.raises(ValueError) as error:
        gateway.set_device_config(DIMMER, "sender_slot", "abc")

    assert "must be one of auto, 0, 1, 2, …, 127, eurid, got 'abc'" in str(error.value)


def test_device_of_an_unknown_eep_takes_only_its_sender_slot(gateway):
    unknown = EURID("01:23:45:69")
    gateway.add_device(
        unknown, DeviceType(manufacturer=None, model="Unknown", eep=EEP("D2-3F-7F"))
    )

    gateway.set_device_config(unknown, "sender_slot", "3")
    with pytest.raises(ValueError, match="no config entity 'ramp_time'"):
        gateway.set_device_config(unknown, "ramp_time", 1)


# --- set_gateway_config() -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("learning_timeout", "60"),
        ("learning_sender", "eurid"),
        ("default_sender", "3"),
    ],
)
def test_gateway_config_option_is_accepted(gateway, key, value):
    gateway.set_gateway_config(key, value)

    assert gateway.config[key] == value


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        pytest.param("note", "x", "no config entity 'note'", id="unknown_key"),
        pytest.param(
            "learning_toggle", "x", "no config entity", id="not_a_config_entity"
        ),
        pytest.param("learning_timeout", "abc", "learning_timeout", id="timeout_text"),
        pytest.param("learning_timeout", "45", "learning_timeout", id="timeout_45"),
        pytest.param("learning_timeout", 60, "learning_timeout", id="timeout_number"),
        pytest.param("learning_sender", "zzz", "learning_sender", id="sender_text"),
        pytest.param("default_sender", 3, "default_sender", id="sender_number"),
    ],
)
def test_gateway_config_that_is_no_option_is_rejected(gateway, key, value, message):
    before = dict(gateway.config)

    with pytest.raises(ValueError, match=message):
        gateway.set_gateway_config(key, value)

    assert gateway.config == before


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

    assert await press_for(gateway, module, 0.2) == [
        "press_start",
        "long_press_start",
        "long_press_end",
    ]


async def test_invalid_value_given_with_the_device_falls_back_to_the_default(
    gateway, module, caplog
):
    """E.g. a stored config from a version with another valid range: the device is still added."""
    with caplog.at_level(logging.WARNING):
        gateway.add_device(
            ROCKER, DeviceType.generic(EEP("F6-02-01")), config={"hold_threshold": 5}
        )

    assert "hold_threshold" in caplog.text
    # the default of 0.5 s: a press of 0.2 s is a click
    assert await press_for(gateway, module, 0.2) == ["press_start", "single_press"]


async def test_hold_threshold_of_0_is_accepted_and_no_press_is_held(gateway, module):
    gateway.add_device(ROCKER, DeviceType.generic(EEP("F6-02-01")))

    gateway.set_device_config(ROCKER, "hold_threshold", 0)

    # longer than the default of 0.5 s
    assert await press_for(gateway, module, 0.6) == ["press_start", "single_press"]
