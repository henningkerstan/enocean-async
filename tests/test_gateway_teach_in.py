"""Tests for 4BS teach-in at the Gateway (module simulated on the serial level)."""

import asyncio

from fake_esp3 import BASE_ID, MODULE_EURID, FakeESP3Module, install
import pytest

from enocean_async import (
    EEP,
    EURID,
    BaseAddress,
    DeviceType,
    Gateway,
    Observable,
    Observation,
)
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENSOR = EURID("01:23:45:67")


def teach_in_query(func: int, type_: int, manufacturer: Manufacturer) -> ERP1Telegram:
    """A 4BS teach-in telegram with EEP and manufacturer ID, as a sensor sends it."""
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes(4), SENSOR)
    telegram.set_bitstring_raw_value(0, 6, func)
    telegram.set_bitstring_raw_value(6, 7, type_)
    telegram.set_bitstring_raw_value(13, 11, manufacturer.id)
    telegram.set_bitstring_raw_value(24, 1, 1)  # with EEP and manufacturer ID
    return telegram


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    await gateway.start_learning(timeout=5)
    yield gateway
    await gateway.stop()


@pytest.fixture
def taught_in(gateway: Gateway) -> list[tuple[EURID, EEP]]:
    taught: list[tuple[EURID, EEP]] = []
    gateway.add_device_taught_in_callback(
        lambda address, eep: taught.append((address, eep))
    )
    return taught


async def settle() -> None:
    """Let the gateway dispatch its callbacks and send its teach-in response."""
    await asyncio.sleep(0.05)


async def test_manufacturer_specific_eep_is_used_if_supported(module, taught_in):
    module.receive(teach_in_query(0x06, 0x01, Manufacturer.ELTAKO))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-06-01.ELTAKO"))]


@pytest.mark.parametrize(
    "manufacturer", [Manufacturer.THERMOKON, Manufacturer.ELTAKO, Manufacturer.RESERVED]
)
async def test_generic_eep_is_used_if_manufacturer_specific_eep_is_not_supported(
    module, taught_in, manufacturer
):
    module.receive(teach_in_query(0x04, 0x02, manufacturer))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-04-02"))]


async def test_teach_in_response_echoes_eep_and_manufacturer_of_the_query(
    module, taught_in
):
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.THERMOKON))
    await settle()

    assert len(module.sent_telegrams) == 1
    response = module.sent_telegrams[0]
    assert response.bitstring_raw_value(0, 6) == 0x04
    assert response.bitstring_raw_value(6, 7) == 0x02
    assert response.bitstring_raw_value(13, 11) == Manufacturer.THERMOKON.id


async def test_repeated_teach_in_with_generic_fallback_registers_once(
    module, taught_in
):
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.THERMOKON))
    await settle()
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.THERMOKON))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-04-02"))]


async def test_re_teach_in_with_another_eep_is_reported(module, gateway, taught_in):
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.ELTAKO))
    await settle()
    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-04-02")), (SENSOR, EEP("A5-02-05"))]
    assert gateway.device_spec(SENSOR).device_type.eep == EEP("A5-02-05")


@pytest.mark.parametrize(
    "manufacturer",
    [Manufacturer.ELTAKO, Manufacturer.RESERVED, Manufacturer.AFRISO_EURO_INDEX],
)
async def test_re_teach_in_with_the_base_eep_keeps_the_registered_variant(
    module, gateway, taught_in, manufacturer
):
    """A variant is not carried on the wire, so the teach-in cannot name it."""
    variant = EEP("A5-30-03.ELTAKO.FSM60B")
    gateway.add_device(address=SENSOR, device_type=DeviceType.generic(variant))

    module.receive(teach_in_query(0x30, 0x03, manufacturer))
    await settle()

    assert taught_in == []
    assert gateway.device_spec(SENSOR).device_type.eep == variant


async def test_re_teach_in_with_another_eep_replaces_a_registered_variant(
    module, gateway, taught_in
):
    gateway.add_device(
        address=SENSOR, device_type=DeviceType.generic(EEP("A5-30-03.ELTAKO.FSM60B"))
    )

    module.receive(teach_in_query(0x30, 0x01, Manufacturer.ELTAKO))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-30-01"))]
    assert gateway.device_spec(SENSOR).device_type.eep == EEP("A5-30-01")


async def test_re_teach_in_with_another_eep_decodes_with_the_new_eep(module, gateway):
    """After a re-teach-in, telegrams are observed as the new EEP defines them, not the old one."""
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)

    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))  # temperature only
    await settle()
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.ELTAKO))  # + humidity
    await settle()
    observations.clear()

    # A5-04-02 data telegram: 50 % humidity, 20 °C
    module.receive(ERP1Telegram(RORG.RORG_4BS, bytes([0x00, 125, 125, 0x0A]), SENSOR))
    await settle()

    decoded = {o.entity: o.values for o in observations if o.device == SENSOR}
    assert decoded["humidity"] == {Observable.HUMIDITY: 50.0}
    assert decoded["temperature"] == {Observable.TEMPERATURE: 20.0}


def sender_of(gateway: Gateway, address: EURID):
    return next(s for s, devices in gateway.sender_slots.items() if address in devices)


async def test_re_teach_in_keeps_the_sender(module, gateway):
    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()
    sender = sender_of(gateway, SENSOR)

    module.receive(teach_in_query(0x04, 0x02, Manufacturer.ELTAKO))
    await settle()

    assert gateway.device_spec(SENSOR).device_type.eep == EEP("A5-04-02")
    assert sender_of(gateway, SENSOR) == sender


async def test_unsupported_eep_is_ignored(module, taught_in):
    module.receive(teach_in_query(0x3F, 0x7F, Manufacturer.THERMOKON))
    await settle()

    assert taught_in == []
    assert module.sent_telegrams == []


# --- UTE teach-in -------------------------------------------------------------------------

ACTUATOR = EURID("01:23:45:68")


def ute_teach_in_query(eep: EEP) -> ERP1Telegram:
    """A UTE teach-in query that expects a response, as a bidirectional device sends it."""
    telegram = ERP1Telegram(RORG.RORG_UTE, bytes(7), ACTUATOR)
    telegram.set_bitstring_raw_value(0, 1, 1)  # bidirectional communication
    telegram.set_bitstring_raw_value(1, 1, 0)  # teach-in response expected
    telegram.set_bitstring_raw_value(2, 2, 0)  # request: teach-in
    telegram.set_bitstring_raw_value(4, 4, 0)  # command: teach-in query
    telegram.set_bitstring_raw_value(8, 8, 0xFF)  # all channels
    telegram.set_bitstring_raw_value(16, 8, Manufacturer.ELTAKO.id & 0xFF)
    telegram.set_bitstring_raw_value(24, 8, Manufacturer.ELTAKO.id >> 8)
    telegram.set_bitstring_raw_value(32, 8, eep.type)
    telegram.set_bitstring_raw_value(40, 8, eep.func)
    telegram.set_bitstring_raw_value(48, 8, eep.rorg)
    return telegram


def ute_responses(module: FakeESP3Module) -> list[int]:
    """Response types (bits 2...3) of the UTE responses the gateway sent."""
    return [
        t.bitstring_raw_value(2, 2)
        for t in module.sent_telegrams
        if t.rorg == RORG.RORG_UTE
    ]


ACCEPTED = 1


async def test_ute_teach_in_registers_the_device(module, gateway, taught_in):
    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()

    assert taught_in == [(ACTUATOR, EEP("D2-01-12"))]
    assert gateway.device_spec(ACTUATOR).device_type.eep == EEP("D2-01-12")
    assert ute_responses(module) == [ACCEPTED]


async def test_ute_re_teach_in_with_the_same_eep_changes_nothing(
    module, gateway, taught_in
):
    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()
    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()

    assert taught_in == [(ACTUATOR, EEP("D2-01-12"))]
    assert ute_responses(module) == [ACCEPTED, ACCEPTED]


async def test_ute_re_teach_in_with_another_eep_is_reported(module, gateway, taught_in):
    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()
    sender = sender_of(gateway, ACTUATOR)

    module.receive(ute_teach_in_query(EEP("D2-05-00")))
    await settle()

    assert taught_in == [(ACTUATOR, EEP("D2-01-12")), (ACTUATOR, EEP("D2-05-00"))]
    assert gateway.device_spec(ACTUATOR).device_type.eep == EEP("D2-05-00")
    assert sender_of(gateway, ACTUATOR) == sender
    assert ute_responses(module) == [ACCEPTED, ACCEPTED]


async def test_ute_re_teach_in_with_the_base_eep_keeps_the_registered_variant(
    module, gateway, taught_in
):
    variant = EEP("A5-30-03.ELTAKO.FSM60B")
    gateway.add_device(address=ACTUATOR, device_type=DeviceType.generic(variant))

    module.receive(ute_teach_in_query(EEP("A5-30-03")))
    await settle()

    assert taught_in == []
    assert gateway.device_spec(ACTUATOR).device_type.eep == variant
