"""Tests for D2-14-41 and the EnOcean STM550 multisensor."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("04:30:7D:42")
HANDLER = EEPHandler(EEP_SPECIFICATIONS[EEP("D2-14-41")])


def decode(payload: bytes):
    telegram = ERP1Telegram(RORG.RORG_VLD, payload, SENDER)
    return HANDLER.decode(telegram)


def decode_fields(fields: dict[tuple[int, int], int]):
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes(9), SENDER)
    for (offset, size), value in fields.items():
        telegram.set_bitstring_raw_value(offset, size, value)
    return HANDLER.decode(telegram)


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
                Observable.TEMPERATURE: 24.2,
                Observable.HUMIDITY: 39.5,
                Observable.ILLUMINATION: 4.0,
                Observable.ACCELERATION_STATUS: "threshold_1",
                Observable.ACCELERATION_X: -0.055,
                Observable.ACCELERATION_Y: 0.05,
                Observable.ACCELERATION_Z: 1.0,
                Observable.CONTACT_STATE: True,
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
                Observable.TEMPERATURE: 24.4,
                Observable.HUMIDITY: 41.0,
                Observable.ILLUMINATION: 0.0,
                Observable.ACCELERATION_STATUS: "threshold_1",
                Observable.ACCELERATION_X: 1.01,
                Observable.ACCELERATION_Y: 0.155,
                Observable.ACCELERATION_Z: 0.165,
                Observable.CONTACT_STATE: True,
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
                Observable.TEMPERATURE: 24.5,
                Observable.HUMIDITY: 41.0,
                Observable.ILLUMINATION: 2.0,
                Observable.ACCELERATION_STATUS: "threshold_1",
                Observable.ACCELERATION_X: -0.08,
                Observable.ACCELERATION_Y: 0.05,
                Observable.ACCELERATION_Z: 0.99,
                Observable.CONTACT_STATE: True,
            },
            id="returned-to-rest",
        ),
    ],
)
def test_real_stm550_telegrams(payload: str, raw: dict, expected: dict):
    """Decode telegrams captured from a real STM550."""
    message = decode(bytes.fromhex(payload))

    assert message.raw == raw
    assert set(message.values) == set(expected)
    for observable, value in expected.items():
        if isinstance(value, float):
            assert message.values[observable].value == pytest.approx(value)
        else:
            assert message.values[observable].value == value


@pytest.mark.parametrize(
    ("field", "observable", "raw", "expected"),
    [
        pytest.param((0, 10), Observable.TEMPERATURE, 0, -40.0, id="temperature-min"),
        pytest.param((0, 10), Observable.TEMPERATURE, 1000, 60.0, id="temperature-max"),
        pytest.param((10, 8), Observable.HUMIDITY, 0, 0.0, id="humidity-min"),
        pytest.param((10, 8), Observable.HUMIDITY, 200, 100.0, id="humidity-max"),
        pytest.param((18, 17), Observable.ILLUMINATION, 0, 0.0, id="illumination-min"),
        pytest.param(
            (18, 17), Observable.ILLUMINATION, 100000, 100000.0, id="illumination-max"
        ),
        pytest.param(
            (37, 10), Observable.ACCELERATION_X, 0, -2.5, id="acceleration-x-min"
        ),
        pytest.param(
            (37, 10), Observable.ACCELERATION_X, 1000, 2.5, id="acceleration-x-max"
        ),
        pytest.param(
            (47, 10), Observable.ACCELERATION_Y, 500, 0.0, id="acceleration-y-zero"
        ),
        pytest.param(
            (57, 10), Observable.ACCELERATION_Z, 700, 1.0, id="acceleration-z-one-g"
        ),
    ],
)
def test_certification_boundaries(field, observable, raw: int, expected: float):
    """Decode profile boundary values from the EEP 2.6.8 certification vectors."""
    message = decode_fields({field: raw})

    assert message.values[observable].value == pytest.approx(expected)


@pytest.mark.parametrize(
    ("field", "observable", "raw"),
    [
        pytest.param(
            (0, 10), Observable.TEMPERATURE, 1021, id="temperature-underrange"
        ),
        pytest.param((0, 10), Observable.TEMPERATURE, 1022, id="temperature-overrange"),
        pytest.param((0, 10), Observable.TEMPERATURE, 1023, id="temperature-error"),
        pytest.param((10, 8), Observable.HUMIDITY, 255, id="humidity-error"),
        pytest.param(
            (18, 17), Observable.ILLUMINATION, 131071, id="illumination-error"
        ),
        pytest.param(
            (37, 10), Observable.ACCELERATION_X, 1021, id="acceleration-x-underrange"
        ),
        pytest.param(
            (47, 10), Observable.ACCELERATION_Y, 1022, id="acceleration-y-overrange"
        ),
        pytest.param(
            (57, 10), Observable.ACCELERATION_Z, 1023, id="acceleration-z-error"
        ),
    ],
)
def test_special_values_are_not_measurements(field, observable, raw: int):
    message = decode_fields({field: raw})

    assert observable not in message.values


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param(0, "periodic_update", id="periodic-update"),
        pytest.param(1, "threshold_1", id="threshold-1"),
        pytest.param(2, "threshold_2", id="threshold-2"),
    ],
)
def test_acceleration_status(raw: int, expected: str):
    message = decode_fields({(35, 2): raw})

    assert message.values[Observable.ACCELERATION_STATUS].value == expected


def test_reserved_acceleration_status_is_not_reported():
    message = decode_fields({(35, 2): 3})

    assert Observable.ACCELERATION_STATUS not in message.values


@pytest.mark.parametrize(
    ("raw", "is_open"),
    [pytest.param(0, True, id="open"), pytest.param(1, False, id="closed")],
)
def test_window_contact(raw: int, is_open: bool):
    message = decode_fields({(67, 1): raw})

    assert message.values[Observable.CONTACT_STATE].value is is_open


def test_stm550_is_listed_in_device_catalog():
    device_type = DEVICE_TYPES["ENOCEAN/STM550"]

    assert device_type.eep == EEP("D2-14-41")
    assert device_type.model == "STM550"
