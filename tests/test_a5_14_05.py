"""Tests for A5-14-05 (vibration/tilt sensor with supply voltage)."""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
SPEC = EEP_SPECIFICATIONS[EEP("A5-14-05")]


def decode(data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(SPEC).decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


async def observe(data: str) -> dict[str, dict[Observable, object]]:
    """The values each entity reports for a telegram, by entity ID."""
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(SPEC).decode(telegram)
    observations: list[Observation] = []
    for observer in SPEC.create_observers(SENDER, observations.append):
        observer.observe(message)
    await asyncio.sleep(0)  # observers emit on the event loop
    return {o.entity: o.values for o in observations}


@pytest.mark.parametrize(
    ("data", "vibration", "voltage"),
    [
        # DB3: supply voltage 0–250 for 0–5 V; DB0.3: LRN bit; DB0.1: vibration
        pytest.param("96000008", False, 3.0, id="no_vibration"),
        pytest.param("9600000A", True, 3.0, id="vibration"),
        pytest.param("0000000A", True, 0.0, id="voltage_min"),
        pytest.param("FA000008", False, 5.0, id="voltage_max"),
    ],
)
def test_vibration_and_supply_voltage(data: str, vibration: bool, voltage: float):
    values = decode(data)

    assert values == {
        Observable.VIBRATION: vibration,
        Observable.VOLTAGE: pytest.approx(voltage),
    }
    assert type(values[Observable.VIBRATION]) is bool


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("96000009", id="DB0.0"),
        pytest.param("9600000C", id="DB0.2"),
    ],
)
def test_unused_bit_is_no_vibration(data: str):
    assert decode(data)[Observable.VIBRATION] is False


def test_reserved_supply_voltage_gives_no_voltage():
    values = decode("FB00000A")

    assert values == {Observable.VIBRATION: True}


async def test_each_entity_reports_its_value():
    assert await observe("9600000A") == {
        "supply_voltage": {Observable.VOLTAGE: pytest.approx(3.0)},
        "vibration": {Observable.VIBRATION: True},
    }


async def test_reserved_supply_voltage_is_not_reported_by_its_entity():
    assert await observe("FB00000A") == {"vibration": {Observable.VIBRATION: True}}


def test_entities():
    assert [entity.id for entity in SPEC.entities] == ["supply_voltage", "vibration"]
