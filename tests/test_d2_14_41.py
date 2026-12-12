"""Tests for D2-14-41 and the EnOcean STM550 multisensor.

Captured telegrams are checked as users get them, as observations by entity; the profile's
boundaries and special values are checked by EEP field ID.
"""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("04:30:7D:42")
SPEC = EEP_SPECIFICATIONS[EEP("D2-14-41")]
HANDLER = EEPHandler(SPEC)


def decode(payload: bytes):
    return HANDLER.decode(ERP1Telegram(RORG.RORG_VLD, payload, SENDER))


def decode_fields(fields: dict[tuple[int, int], int]):
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes(9), SENDER)
    for (offset, size), value in fields.items():
        telegram.set_bitstring_raw_value(offset, size, value)
    return HANDLER.decode(telegram)


async def observe(payload: bytes) -> dict[str, dict[Observable, object]]:
    """The values each entity reports for a telegram, by entity ID."""
    observations: list[Observation] = []
    message = decode(payload)
    for factory in SPEC.observers:
        factory(SENDER, observations.append).decode(message)
    await asyncio.sleep(0)  # observers emit on the event loop
    return {o.entity: o.values for o in observations}


@pytest.mark.parametrize(
    ("payload", "raw", "expected"),
    [
        pytest.param(
            "A093C0008BD2FF5780",
            {
                "TMP": 642,
                "HUM": 79,
                "ILL": 4,
                "ACC": 1,
                "ACX": 489,
                "ACY": 510,
                "ACZ": 700,
                "CO": 0,
            },
            {
                "temperature": {Observable.TEMPERATURE: 24.2},
                "humidity": {Observable.HUMIDITY: 39.5},
                "illumination": {Observable.ILLUMINATION: 4.0},
                "acceleration_status": {Observable.ACCELERATION_STATUS: "threshold_1"},
                "acceleration_x": {Observable.ACCELERATION: -0.055},
                "acceleration_y": {Observable.ACCELERATION: 0.05},
                "acceleration_z": {Observable.ACCELERATION: 1.0},
                "contact_state": {Observable.CONTACT_STATE: True},
            },
            id="stationary-open-window",
        ),
        pytest.param(
            "A11480000D7D09C2A0",
            {
                "TMP": 644,
                "HUM": 82,
                "ILL": 0,
                "ACC": 1,
                "ACX": 702,
                "ACY": 531,
                "ACZ": 533,
                "CO": 0,
            },
            {
                "temperature": {Observable.TEMPERATURE: 24.4},
                "humidity": {Observable.HUMIDITY: 41.0},
                "illumination": {Observable.ILLUMINATION: 0.0},
                "acceleration_status": {Observable.ACCELERATION_STATUS: "threshold_1"},
                "acceleration_x": {Observable.ACCELERATION: 1.01},
                "acceleration_y": {Observable.ACCELERATION: 0.155},
                "acceleration_z": {Observable.ACCELERATION: 0.165},
                "contact_state": {Observable.CONTACT_STATE: True},
            },
            id="teach-in-button-movement",
        ),
        pytest.param(
            "A15480004BC8FF5740",
            {
                "TMP": 645,
                "HUM": 82,
                "ILL": 2,
                "ACC": 1,
                "ACX": 484,
                "ACY": 510,
                "ACZ": 698,
                "CO": 0,
            },
            {
                "temperature": {Observable.TEMPERATURE: 24.5},
                "humidity": {Observable.HUMIDITY: 41.0},
                "illumination": {Observable.ILLUMINATION: 2.0},
                "acceleration_status": {Observable.ACCELERATION_STATUS: "threshold_1"},
                "acceleration_x": {Observable.ACCELERATION: -0.08},
                "acceleration_y": {Observable.ACCELERATION: 0.05},
                "acceleration_z": {Observable.ACCELERATION: 0.99},
                "contact_state": {Observable.CONTACT_STATE: True},
            },
            id="returned-to-rest",
        ),
    ],
)
async def test_real_stm550_telegrams(payload: str, raw: dict, expected: dict):
    """Telegrams captured from a real STM550: the fields, and what each entity reports."""
    assert decode(bytes.fromhex(payload)).raw == raw

    observed = await observe(bytes.fromhex(payload))

    assert observed.keys() == expected.keys()
    for entity, values in expected.items():
        assert observed[entity].keys() == values.keys()
        for observable, value in values.items():
            if isinstance(value, float):
                assert observed[entity][observable] == pytest.approx(value)
            else:
                assert observed[entity][observable] == value


@pytest.mark.parametrize(
    ("field", "field_id", "raw", "expected"),
    [
        pytest.param((0, 10), "TMP", 0, -40.0, id="temperature-min"),
        pytest.param((0, 10), "TMP", 1000, 60.0, id="temperature-max"),
        pytest.param((10, 8), "HUM", 0, 0.0, id="humidity-min"),
        pytest.param((10, 8), "HUM", 200, 100.0, id="humidity-max"),
        pytest.param((18, 17), "ILL", 0, 0.0, id="illumination-min"),
        pytest.param((18, 17), "ILL", 100000, 100000.0, id="illumination-max"),
        pytest.param((37, 10), "ACX", 0, -2.5, id="acceleration-x-min"),
        pytest.param((37, 10), "ACX", 1000, 2.5, id="acceleration-x-max"),
        pytest.param((47, 10), "ACY", 500, 0.0, id="acceleration-y-zero"),
        pytest.param((57, 10), "ACZ", 700, 1.0, id="acceleration-z-one-g"),
    ],
)
def test_certification_boundaries(field, field_id: str, raw: int, expected: float):
    """Profile boundary values from the EEP 2.6.8 certification vectors."""
    message = decode_fields({field: raw})

    assert message.field_values[field_id].value == pytest.approx(expected)


@pytest.mark.parametrize(
    ("field", "field_id", "raw"),
    [
        pytest.param((0, 10), "TMP", 1021, id="temperature-underrange"),
        pytest.param((0, 10), "TMP", 1022, id="temperature-overrange"),
        pytest.param((0, 10), "TMP", 1023, id="temperature-error"),
        pytest.param((10, 8), "HUM", 255, id="humidity-error"),
        pytest.param((18, 17), "ILL", 131071, id="illumination-error"),
        pytest.param((37, 10), "ACX", 1021, id="acceleration-x-underrange"),
        pytest.param((47, 10), "ACY", 1022, id="acceleration-y-overrange"),
        pytest.param((57, 10), "ACZ", 1023, id="acceleration-z-error"),
    ],
)
def test_special_values_are_not_measurements(field, field_id: str, raw: int):
    message = decode_fields({field: raw})

    assert field_id not in message.field_values


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param(0, "periodic_update", id="periodic-update"),
        pytest.param(1, "threshold_1", id="threshold-1"),
        pytest.param(2, "threshold_2", id="threshold-2"),
        pytest.param(3, None, id="reserved"),
    ],
)
def test_acceleration_status(raw: int, expected: str | None):
    message = decode_fields({(35, 2): raw})

    if expected is None:
        assert "ACC" not in message.field_values
    else:
        assert message.field_values["ACC"].value == expected


@pytest.mark.parametrize(
    ("raw", "is_open"),
    [pytest.param(0, True, id="open"), pytest.param(1, False, id="closed")],
)
def test_window_contact(raw: int, is_open: bool):
    message = decode_fields({(67, 1): raw})

    assert message.field_values["CO"].value is is_open


def test_entities():
    assert [entity.id for entity in SPEC.entities] == [
        "temperature",
        "humidity",
        "illumination",
        "acceleration_status",
        "contact_state",
        "acceleration_x",
        "acceleration_y",
        "acceleration_z",
    ]
