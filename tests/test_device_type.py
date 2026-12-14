"""Tests for the device type catalog: IDs, operating modes, the products of each variant, and the config of a product."""

import asyncio
from collections import defaultdict
import copy
import logging
import pickle

from fake_esp3 import FakeESP3Module, install, settle
import pytest

from enocean_async import EEP, EURID, Gateway, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.device_type import _MANUFACTURER_TYPES, DeviceType
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.gateway import _config_value_error
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

HANDLE = EEP("F6-10-00", Manufacturer.ELTAKO)
SENDER = EURID("01:02:03:04")


@pytest.mark.parametrize(
    ("mode", "device_type_id"),
    [
        pytest.param(None, "ELTAKO/FFG7B", id="factory_setting"),
        pytest.param("F6-10-00", "ELTAKO/FFG7B/F6-10-00", id="other_mode"),
    ],
)
def test_mode_is_part_of_the_id_only_when_set(mode: str | None, device_type_id: str):
    device_type = DeviceType(Manufacturer.ELTAKO, "FFG7B", HANDLE, mode=mode)

    assert device_type.id == device_type_id


def test_a_product_has_one_entry_per_mode():
    entries = defaultdict(list)
    for device_type in _MANUFACTURER_TYPES:
        entries[(device_type.manufacturer, device_type.model)].append(device_type)

    for product, modes in entries.items():
        # one factory setting, and each mode sends its own EEP
        assert [m.mode for m in modes].count(None) == 1, product
        assert len({m.eep for m in modes}) == len(modes), product


def test_every_manufacturer_variant_has_a_product():
    """A user interface can then offer a manufacturer's variant through its products."""
    product_eeps = {device_type.eep for device_type in _MANUFACTURER_TYPES}

    without = sorted(
        str(eep)
        for eep in EEP_SPECIFICATIONS
        if eep.manufacturer is not None and eep not in product_eeps
    )

    assert without == []


# --- config of a product ------------------------------------------------------------------

# A product whose buttons count as released sooner than those of its profile, with timings
# short enough to test.
PUSH_BUTTON = DeviceType(
    Manufacturer.ELTAKO,
    "Push button",
    EEP("F6-01-01"),
    config={"hold_threshold": 0.1, "release_timeout": 0.3},
)

# Contacts, a key card switch and a key switch: they can stay closed for long
STAY_PRESSED = [
    "ELTAKO/FKF65",
    "ELTAKO/FPE-1",
    "ELTAKO/FSM61",
    "ELTAKO/FASM60",
    "ELTAKO/FSMTB",
    "ELTAKO/F4USM61B",
]


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    yield gateway
    await gateway.stop()


def release_timeout(gateway: Gateway) -> float:
    """The release timeout the registered device starts with."""
    return gateway._Gateway__devices[SENDER].config["release_timeout"]


def release_timeout_entity(gateway: Gateway):
    (entity,) = [
        entity
        for entity in gateway.device_spec(SENDER).entities
        if entity.id == "release_timeout"
    ]
    return entity


async def press_for(gateway: Gateway, module: FakeESP3Module, seconds: float) -> list:
    """Press the push button for a while: the button events before and at its release."""
    events: list[str] = []
    gateway.add_observation_callback(
        lambda o: (
            events.append(o.values[Observable.BUTTON_EVENT])
            if o.device == SENDER and Observable.BUTTON_EVENT in o.values
            else None
        )
    )
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x10]), SENDER, 0x30))
    await asyncio.sleep(seconds)
    held = list(events)
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x00]), SENDER, 0x20))
    await settle()
    return [held, events[len(held) :]]


@pytest.mark.parametrize("device_type_id", STAY_PRESSED)
async def test_contact_that_stays_closed_is_added_without_release_timeout(
    gateway, device_type_id: str
):
    """Its button is not counted as released while its release telegram has not come."""
    gateway.add_device(SENDER, DEVICE_TYPES[device_type_id])

    assert release_timeout(gateway) == 0
    assert release_timeout_entity(gateway).config_spec.default == 0


@pytest.mark.parametrize(
    "device_type_id",
    [
        pytest.param("ELTAKO/F1T55E", id="pushbutton"),
        # some of its release telegrams were lost in the captures
        pytest.param("ELTAKO/FNSN55EB", id="proximity_sensor"),
        pytest.param("ELTAKO/FS55E", id="switch_without_release_telegram"),
        pytest.param("ELTAKO/FZS65", id="pull_switch"),
        pytest.param("EEP/F6-01-01", id="generic_profile"),
    ],
)
async def test_other_device_is_added_with_the_release_timeout_of_its_profile(
    gateway, device_type_id: str
):
    gateway.add_device(SENDER, DEVICE_TYPES[device_type_id])

    assert release_timeout(gateway) == 10.0
    assert release_timeout_entity(gateway).config_spec.default == 10.0


def test_config_of_a_product_fits_its_profile():
    """A value its profile would not take is not applied when the device is added."""
    for device_type in DEVICE_TYPES.values():
        entities = {
            entity.id: entity
            for entity in EEP_SPECIFICATIONS[device_type.eep].entities
            if entity.config_spec is not None
        }
        for key, value in device_type.config.items():
            assert key in entities, device_type.id
            assert _config_value_error(entities[key], value) is None, device_type.id


def test_config_is_no_part_of_the_hash():
    """Device types are used in sets and as keys, also those with a config."""
    assert hash(PUSH_BUTTON) == hash(
        DeviceType(Manufacturer.ELTAKO, "Push button", EEP("F6-01-01"))
    )


def test_config_of_a_product_cannot_be_changed():
    """The catalog entries are shared: changing one must not change every later add_device()."""
    values = {"release_timeout": 0}
    device_type = DeviceType(
        Manufacturer.ELTAKO, "Key card", EEP("F6-01-01"), config=values
    )
    values["release_timeout"] = 5

    with pytest.raises(TypeError):
        device_type.config["release_timeout"] = 5  # type: ignore[index]
    assert device_type.config == {"release_timeout": 0}
    assert copy.deepcopy(device_type) == device_type
    assert pickle.loads(pickle.dumps(device_type)) == device_type


async def test_gateway_applies_the_config_of_a_product(gateway, module):
    gateway.add_device(SENDER, PUSH_BUTTON)

    # the release timeout of the product ended the press before the release telegram came
    assert await press_for(gateway, module, 0.5) == [
        ["pressed", "held", "released"],
        [],
    ]


async def test_config_given_with_the_device_wins_over_that_of_its_product(
    gateway, module
):
    gateway.add_device(SENDER, PUSH_BUTTON, config={"release_timeout": 0})

    assert await press_for(gateway, module, 0.5) == [["pressed", "held"], ["released"]]


async def test_invalid_config_given_with_the_device_keeps_that_of_its_product(
    gateway, module, caplog
):
    """E.g. a stored value from a version with another valid range."""
    with caplog.at_level(logging.WARNING):
        gateway.add_device(SENDER, PUSH_BUTTON, config={"release_timeout": -1})

    assert "release_timeout" in caplog.text
    # not the 10 s of the profile: the product's timeout ended the press
    assert await press_for(gateway, module, 0.5) == [
        ["pressed", "held", "released"],
        [],
    ]


async def test_invalid_config_of_a_product_keeps_that_of_its_profile(gateway, caplog):
    product = DeviceType(
        Manufacturer.ELTAKO,
        "Push button",
        EEP("F6-01-01"),
        config={"release_timeout": -1},
    )

    with caplog.at_level(logging.WARNING):
        gateway.add_device(SENDER, product)

    assert "release_timeout" in caplog.text
    assert release_timeout(gateway) == 10.0
    assert release_timeout_entity(gateway).config_spec.default == 10.0
