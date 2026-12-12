"""Tests for D2-14-40: the telegram of D2-14-41 without the window contact."""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
SPEC = EEP_SPECIFICATIONS[EEP("D2-14-40")]

TMP = (0, 10)
HUM = (10, 8)
ILL = (18, 17)
ACC = (35, 2)
ACX = (37, 10)
ACY = (47, 10)
ACZ = (57, 10)
RESERVED = (67, 5)


def decode(fields: dict[tuple[int, int], int]) -> EEPMessage:
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes(9), SENDER)
    for (offset, size), value in fields.items():
        telegram.set_bitstring_raw_value(offset, size, value)
    return EEPHandler(SPEC).decode(telegram)


async def test_each_entity_reports_its_value():
    message = decode({TMP: 642, HUM: 79, ILL: 4, ACC: 1, ACX: 489, ACY: 510, ACZ: 700})
    observations: list[Observation] = []
    for factory in SPEC.observers:
        factory(SENDER, observations.append).decode(message)
    await asyncio.sleep(0)  # observers emit on the event loop

    assert {o.entity: o.values for o in observations} == {
        "temperature": {Observable.TEMPERATURE: pytest.approx(24.2)},
        "humidity": {Observable.HUMIDITY: pytest.approx(39.5)},
        "illumination": {Observable.ILLUMINATION: pytest.approx(4.0)},
        "acceleration_status": {Observable.ACCELERATION_STATUS: "threshold_1"},
        "acceleration_x": {Observable.ACCELERATION: pytest.approx(-0.055)},
        "acceleration_y": {Observable.ACCELERATION: pytest.approx(0.05)},
        "acceleration_z": {Observable.ACCELERATION: pytest.approx(1.0)},
    }


def test_reserved_bits_are_no_window_contact():
    message = decode({TMP: 642, RESERVED: 0b11111})

    assert "CO" not in message.raw
    assert Observable.CONTACT_STATE not in message.values
    assert message.field_values["TMP"].value == pytest.approx(24.2)


@pytest.mark.parametrize(
    ("field", "field_id", "raw"),
    [
        pytest.param(TMP, "TMP", 1023, id="temperature-error"),
        pytest.param(HUM, "HUM", 255, id="humidity-error"),
        pytest.param(ILL, "ILL", 131071, id="illumination-error"),
        pytest.param(ACC, "ACC", 3, id="acceleration-status-reserved"),
        pytest.param(ACX, "ACX", 1021, id="acceleration-x-underrange"),
        pytest.param(ACY, "ACY", 1022, id="acceleration-y-overrange"),
        pytest.param(ACZ, "ACZ", 1023, id="acceleration-z-error"),
    ],
)
def test_special_values_are_not_measurements(field, field_id: str, raw: int):
    assert field_id not in decode({field: raw}).field_values


def test_entities():
    assert [entity.id for entity in SPEC.entities] == [
        "temperature",
        "humidity",
        "illumination",
        "acceleration_status",
        "acceleration_x",
        "acceleration_y",
        "acceleration_z",
    ]
