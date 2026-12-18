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
        # one factory setting, and each mode sends its own EEP, or the same EEP with other
        # entities (a second sender ID, such as the third rocker of an F6T55EB)
        assert [m.mode for m in modes].count(None) == 1, product
        assert len({(m.eep, m.absent_entities) for m in modes}) == len(modes), product
        eeps = [m.eep for m in modes]
        for mode in modes:
            if eeps.count(mode.eep) > 1:
                assert mode.mode in (None, "second ID"), product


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

# Contacts, a key card switch and a key switch: they can stay closed for long; and a proximity
# sensor, at which a hand can stay
STAY_PRESSED = [
    "ELTAKO/FKF65",
    "ELTAKO/FPE-1",
    "ELTAKO/FSM61",
    "ELTAKO/FASM60",
    "ELTAKO/FSMTB",
    "ELTAKO/F4USM61B",
    "ELTAKO/FNSN55EB",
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


async def test_switch_that_stays_where_it_is_put_reports_one_pressed_per_switching(
    gateway, module: FakeESP3Module
):
    """An FS55E sends 0x76 at the top (b0) and 0x56 at the bottom (b1), never a release."""
    events: list[tuple[str, str]] = []
    gateway.add_observation_callback(
        lambda o: (
            events.append((o.entity, o.values[Observable.BUTTON_EVENT]))
            if o.device == SENDER and Observable.BUTTON_EVENT in o.values
            else None
        )
    )
    gateway.add_device(SENDER, DEVICE_TYPES["ELTAKO/FS55E"])

    for data in (0x76, 0x56, 0x76):
        module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, 0x30))
        # longer than the hold threshold of its profile, 0.4 s
        await asyncio.sleep(0.5)

    assert DEVICE_TYPES["ELTAKO/FS55E"].config == {
        "hold_threshold": 0,
        "release_timeout": 0,
    }
    assert events == [("b0", "pressed"), ("b1", "pressed"), ("b0", "pressed")]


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


def test_absent_entities_given_as_a_set_keep_the_device_type_hashable():
    device_type = DeviceType(
        Manufacturer.ELTAKO,
        "2-way pushbutton",
        EEP("F6-02-01"),
        absent_entities={"a0", "a1"},  # type: ignore[arg-type]
    )

    assert device_type.absent_entities == frozenset({"a0", "a1"})
    assert {device_type: 1}[device_type] == 1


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


# --- entities a product does not have -------------------------------------------------------

ABSENT = [
    # it sends the VOC index (VOC ID 27) only, never the total VOC (VOC ID 0)
    pytest.param("ELTAKO/FLT58", {"tvoc"}, id="FLT58"),
    # data byte 0 is 0x08 in A5-07-01: "supply voltage not supported"
    pytest.param("ELTAKO/FB65B", {"supply_voltage"}, id="FB65B"),
    pytest.param("ELTAKO/FB55EB", {"supply_voltage"}, id="FB55EB"),
    pytest.param("ELTAKO/FBHT55ESB/A5-07-01", {"supply_voltage"}, id="FBHT55ESB_TF"),
    pytest.param("ELTAKO/F4USM61B/A5-07-01", {"supply_voltage"}, id="F4USM61B_mode_8"),
    # a module without a light sensor: the brightness is always 0
    pytest.param("ELTAKO/F4USM61B/A5-08-01", {"illumination"}, id="F4USM61B_mode_3"),
    # the third rocker, on the second sender ID
    pytest.param("ELTAKO/F6T55EB/SECOND-ID", {"a0", "a1"}, id="F6T55EB_second_ID"),
    # Eltako's telegram list: the codes of one rocker only, 0x70 and 0x50
    pytest.param("ELTAKO/F2T55E", {"a0", "a1"}, id="F2T55E"),
    pytest.param("ELTAKO/F2T55EB", {"a0", "a1"}, id="F2T55EB"),
    pytest.param("ELTAKO/F2ZT55E", {"a0", "a1"}, id="F2ZT55E"),
    pytest.param("ELTAKO/FHS2", {"a0", "a1"}, id="FHS2"),
    pytest.param("ELTAKO/FMH2", {"a0", "a1"}, id="FMH2"),
    pytest.param("ELTAKO/FMH2S", {"a0", "a1"}, id="FMH2S"),
    pytest.param("ELTAKO/FSM61", {"a0", "a1"}, id="FSM61"),
    pytest.param("ELTAKO/FASM60", {"a0", "a1"}, id="FASM60"),
    pytest.param("ELTAKO/FSMTB", {"a0", "a1"}, id="FSMTB"),
    pytest.param("ELTAKO/FS55E", {"a0", "a1"}, id="FS55E"),
    # 0x30 (pull) only
    pytest.param("ELTAKO/FZS65", {"a1", "b0", "b1"}, id="FZS65"),
    # total VOC in ppb only
    pytest.param("ELTAKO/FLGTF55E", {"tvoc_mass"}, id="FLGTF55E"),
    # its manual has a night temperature of its own, not a setback of 0 to 5 K
    pytest.param("ELTAKO/FTAF55ED", {"night_setback"}, id="FTAF55ED"),
    # no manual tells whether these older models confirm their contact
    pytest.param("ELTAKO/FTAF55D", {"heating"}, id="FTAF55D"),
    pytest.param("ELTAKO/FTAF65D", {"heating"}, id="FTAF65D"),
    pytest.param("ELTAKO/FTR65HS", {"heating"}, id="FTR65HS"),
]


def entity_ids(gateway: Gateway) -> set[str]:
    return {entity.id for entity in gateway.device_spec(SENDER).entities}


def test_absent_entities_are_entities_of_the_profile():
    """A typo would hide nothing: every absent entity is one of the profile's, and none is a
    config entity, which add_device() and set_device_config() still take."""
    for device_type in DEVICE_TYPES.values():
        entities = {
            entity.id
            for entity in EEP_SPECIFICATIONS[device_type.eep].entities
            if entity.config_spec is None
        }
        assert device_type.absent_entities <= entities, device_type.id


@pytest.mark.parametrize(("device_type_id", "absent"), ABSENT)
async def test_product_has_no_entities_it_does_not_have(
    gateway, device_type_id: str, absent: set[str]
):
    device_type = DEVICE_TYPES[device_type_id]
    profile = {entity.id for entity in EEP_SPECIFICATIONS[device_type.eep].entities}

    gateway.add_device(SENDER, device_type)

    assert device_type.absent_entities == absent
    assert not entity_ids(gateway) & absent
    assert profile - absent <= entity_ids(gateway)


@pytest.mark.parametrize(
    ("device_type_id", "kept"),
    [
        pytest.param("ELTAKO/F6T55EB", {"a0", "a1", "b0", "b1"}, id="F6T55EB_first_ID"),
        pytest.param(
            "EEP/A5-07-01", {"supply_voltage", "motion"}, id="generic_profile"
        ),
        pytest.param("ELTAKO/FTFSB", {"humidity", "temperature"}, id="product_without"),
    ],
)
async def test_other_device_has_every_entity_of_its_profile(
    gateway, device_type_id: str, kept: set[str]
):
    gateway.add_device(SENDER, DEVICE_TYPES[device_type_id])

    assert kept <= entity_ids(gateway)
    assert DEVICE_TYPES[device_type_id].absent_entities == frozenset()


@pytest.mark.parametrize(
    ("device_type", "observed"),
    [
        pytest.param(
            DEVICE_TYPES["ELTAKO/F4USM61B/A5-08-01"],
            {"supply_voltage", "motion"},
            id="product_without_brightness",
        ),
        pytest.param(
            DeviceType(
                Manufacturer.ELTAKO,
                "Motion sensor",
                EEP("A5-08-01", Manufacturer.ELTAKO),
            ),
            {"supply_voltage", "illumination", "motion"},
            id="product_with_brightness",
        ),
    ],
)
async def test_absent_entity_is_not_observed(
    gateway, module: FakeESP3Module, device_type: DeviceType, observed: set[str]
):
    """An F4USM61B in mode 3 sends a brightness of 0; it is no value of the device."""
    entities: set[str] = set()
    gateway.add_observation_callback(
        lambda o: entities.add(o.entity) if o.device == SENDER else None
    )
    gateway.add_device(SENDER, device_type)

    # as an F4USM61B in mode 3 sent it: 3.0 V, brightness 0, motion
    module.receive(ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("9600000D"), SENDER, 0x00))
    await settle()

    assert entities - {"rssi", "last_seen", "telegram_count"} == observed


def test_second_id_of_the_f6t55eb_has_an_entry_of_its_own():
    second = DEVICE_TYPES["ELTAKO/F6T55EB/SECOND-ID"]

    assert (second.model, second.eep, second.mode) == (
        "F6T55EB",
        EEP("F6-02-01"),
        "second ID",
    )
