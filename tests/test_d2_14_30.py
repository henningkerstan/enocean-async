"""Tests for D2-14-30 (smoke detector with temperature, humidity and air analysis)."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
SPEC = EEP_SPECIFICATIONS[EEP("D2-14-30")]

# offset and size of each field
FIELDS = {
    "smoke": (0, 1),
    "fault": (1, 1),
    "maintenance": (2, 1),
    "humidity_condition": (3, 1),
    "temperature_condition": (4, 1),
    "weeks": (5, 8),
    "energy": (13, 2),
    "lifetime": (15, 8),
    "temperature": (23, 8),
    "humidity": (31, 8),
    "comfort": (39, 2),
    "air": (41, 3),
}


def decode(**fields: int) -> EEPMessage:
    """Decode a telegram with the given raw values; the other fields are 0."""
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes(6), SENDER)
    for name, value in fields.items():
        telegram.set_bitstring_raw_value(*FIELDS[name], value)
    return EEPHandler(SPEC).decode(telegram)


def values(message: EEPMessage) -> dict[Observable, object]:
    return {o: v.value for o, v in message.values.items()}


def test_bit_order() -> None:
    """A telegram written out by hand, so that the offsets do not only match themselves."""
    # smoke 1, fault 0, conditions 0 1 0, weeks 00001010, energy 01, lifetime 00111100,
    # temperature 01101001, humidity 01011010, comfort 01, air 010, unused 0000
    bitstring = "10010000010100100111100011010010101101001010"
    data = int(bitstring + "0000", 2).to_bytes(6)
    message = EEPHandler(SPEC).decode(ERP1Telegram(RORG.RORG_VLD, data, SENDER))

    assert values(message) == {
        Observable.SMOKE_DETECTED: True,
        Observable.ERROR_LEVEL: False,
        Observable.REMAINING_LIFETIME: 60,
        Observable.TEMPERATURE: pytest.approx(21.0),
        Observable.HUMIDITY: pytest.approx(45.0),
    }
    decoded = {field: value.value for field, value in message.decoded.items()}
    assert decoded["SMA_MAINT"] == "OK"
    assert decoded["SMA_HUM"] == "Not OK"
    assert decoded["SMA_TMP"] == "OK"
    assert decoded["SMA_TIME"] == 10
    assert decoded["ES"] == "Medium"
    assert decoded["HCI"] == "Medium"
    assert decoded["IAQTH"] == "High humidity"


@pytest.mark.parametrize("raw", [0, 1])
def test_smoke_and_fault(raw: int) -> None:
    assert values(decode(smoke=raw))[Observable.SMOKE_DETECTED] is bool(raw)
    assert values(decode(fault=raw))[Observable.ERROR_LEVEL] is bool(raw)


def test_alarm_conditions_do_not_change_the_alarm() -> None:
    conditions = {
        "maintenance": 1,
        "humidity_condition": 1,
        "temperature_condition": 1,
    }
    assert values(decode(smoke=1, **conditions)) == values(decode(smoke=1))


@pytest.mark.parametrize(
    ("field", "raw", "observable", "expected", "unit"),
    [
        ("temperature", 0, Observable.TEMPERATURE, 0, "°C"),
        ("temperature", 250, Observable.TEMPERATURE, 50, "°C"),
        ("humidity", 0, Observable.HUMIDITY, 0, "%"),
        ("humidity", 200, Observable.HUMIDITY, 100, "%"),
        ("lifetime", 0, Observable.REMAINING_LIFETIME, 0, "m"),
        ("lifetime", 120, Observable.REMAINING_LIFETIME, 120, "m"),
    ],
)
def test_ends_of_the_scales(
    field: str, raw: int, observable: Observable, expected: float, unit: str
) -> None:
    value = decode(**{field: raw}).values[observable]
    assert value.value == pytest.approx(expected)
    assert value.unit == unit


@pytest.mark.parametrize(
    ("field", "raw", "observable"),
    [
        ("temperature", 251, Observable.TEMPERATURE),
        ("temperature", 255, Observable.TEMPERATURE),
        ("humidity", 201, Observable.HUMIDITY),
        ("humidity", 255, Observable.HUMIDITY),
        ("lifetime", 121, Observable.REMAINING_LIFETIME),
        ("lifetime", 255, Observable.REMAINING_LIFETIME),
    ],
)
def test_reserved_and_error_values_give_no_value(
    field: str, raw: int, observable: Observable
) -> None:
    assert observable not in decode(**{field: raw}).values
