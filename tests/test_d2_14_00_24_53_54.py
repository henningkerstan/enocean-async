"""Tests for D2-14-00 and D2-14-24 (family D2-14-00...24) and the leak detectors D2-14-53/54."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def decode(eep: str, data: str) -> EEPMessage:
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes.fromhex(data), SENDER)
    return EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)


def values(eep: str, data: str) -> dict:
    return {o: v.value for o, v in decode(eep, data).values.items()}


def bits(size: int, **fields: tuple[int, int, int]) -> str:
    """A telegram of ``size`` bytes with each field (offset, size, value) set."""
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes(size), SENDER)
    for offset, length, value in fields.values():
        telegram.set_bitstring_raw_value(offset, length, value)
    return telegram.telegram_data.hex()


# --- D2-14-00: TMP9 at 0 (0...500 for 0...50 °C), HUM at 9 (0...200 for 0...100 %) ---------


def test_d2_14_00_bit_order():
    # temperature 250 = 0 1111 1010, humidity 100 = 0110 0100
    assert values("D2-14-00", "7D3200") == {
        Observable.TEMPERATURE: pytest.approx(25.0),
        Observable.HUMIDITY: pytest.approx(50.0),
    }


@pytest.mark.parametrize(
    ("tmp", "hum", "expected"),
    [
        pytest.param(
            0,
            0,
            {Observable.TEMPERATURE: 0.0, Observable.HUMIDITY: 0.0},
            id="lowest",
        ),
        pytest.param(
            500,
            200,
            {Observable.TEMPERATURE: 50.0, Observable.HUMIDITY: 100.0},
            id="highest",
        ),
        pytest.param(511, 255, {}, id="sensor_errors"),
        pytest.param(501, 201, {}, id="reserved"),
    ],
)
def test_d2_14_00_temperature_and_humidity(tmp: int, hum: int, expected: dict):
    data = bits(3, tmp=(0, 9, tmp), hum=(9, 8, hum))

    assert values("D2-14-00", data) == {
        o: pytest.approx(v) for o, v in expected.items()
    }


# --- D2-14-24: ILL at 0 (0...100000 lx), ES at 17 ------------------------------------------


@pytest.mark.parametrize(
    ("ill", "es", "illumination", "energy_storage"),
    [
        pytest.param(0, 0, 0.0, "High", id="dark_high"),
        pytest.param(54321, 2, 54321.0, "Low", id="day_low"),
        pytest.param(100000, 3, 100000.0, "Critical", id="brightest_critical"),
        pytest.param(131071, 1, None, "Medium", id="sensor_error"),
    ],
)
def test_d2_14_24_illumination_and_energy_storage(
    ill: int, es: int, illumination: float | None, energy_storage: str
):
    message = decode("D2-14-24", bits(3, ill=(0, 17, ill), es=(17, 2, es)))

    expected = {} if illumination is None else {Observable.ILLUMINATION: illumination}
    assert {o: v.value for o, v in message.values.items()} == expected
    # the energy storage status is decoded, but has no observable
    assert message.decoded["ES"].value == energy_storage


def test_d2_14_24_bit_order():
    # 100000 lx = 1 1000 0110 1010 0000, energy storage 3 (critical)
    message = decode("D2-14-24", "C35060")

    assert message.values[Observable.ILLUMINATION].value == pytest.approx(100000.0)
    assert message.decoded["ES"].value == "Critical"


# --- D2-14-53 and D2-14-54: leak detectors ------------------------------------------------


@pytest.mark.parametrize(
    ("data", "water", "past_leak"),
    [
        pytest.param("00", False, "No leak detected", id="dry"),
        pytest.param("40", True, "No leak detected", id="leak"),
        pytest.param("20", False, "Leak detected", id="dry_after_a_leak"),
        pytest.param("80", None, "No leak detected", id="sensor_error"),
        pytest.param("C0", None, "No leak detected", id="undefined"),
    ],
)
def test_d2_14_53_leak_detection(data: str, water: bool | None, past_leak: str):
    message = decode("D2-14-53", data)

    expected = {} if water is None else {Observable.WATER_DETECTED: water}
    assert {o: v.value for o, v in message.values.items()} == expected
    # the past leak detection is decoded, but has no observable
    assert message.decoded["PLD"].value == past_leak


def test_d2_14_54_bit_order():
    # leak 01, past leak 0, temperature 250 = 0 1111 1010, humidity 100 = 0110 0100
    assert values("D2-14-54", "4FA640") == {
        Observable.WATER_DETECTED: True,
        Observable.TEMPERATURE: pytest.approx(25.0),
        Observable.HUMIDITY: pytest.approx(50.0),
    }


@pytest.mark.parametrize(
    ("tmp", "hum", "expected"),
    [
        pytest.param(
            500,
            200,
            {Observable.TEMPERATURE: 50.0, Observable.HUMIDITY: 100.0},
            id="highest",
        ),
        pytest.param(511, 200, {Observable.HUMIDITY: 100.0}, id="temperature_error"),
        pytest.param(0, 254, {Observable.TEMPERATURE: 0.0}, id="humidity_invalid"),
        pytest.param(
            0, 255, {Observable.TEMPERATURE: 0.0}, id="humidity_not_supported"
        ),
    ],
)
def test_d2_14_54_temperature_and_humidity(tmp: int, hum: int, expected: dict):
    data = bits(3, ld=(0, 2, 0), tmp=(3, 9, tmp), hum=(12, 8, hum))

    assert values("D2-14-54", data) == {
        Observable.WATER_DETECTED: False,
        **{o: pytest.approx(v) for o, v in expected.items()},
    }
