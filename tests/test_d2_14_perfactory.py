"""Tests for the family D2-14-00...24 (submitter: Perfactory)."""

import math

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")

SIZES = {
    "TMP": 9,
    "HUM": 8,
    "ILL": 17,
    "VOC": 8,
    "TVOC": 8,
    "CO2": 8,
    "BAR": 9,
    "PR": 2,
    "BA": 2,
    "BB": 2,
    "ES": 2,
}

# the offset of each parameter, from the page of each type
LAYOUTS = {
    "00": {"TMP": 0, "HUM": 9},
    "01": {"TMP": 0, "HUM": 9, "BA": 17, "BB": 19},
    "02": {"VOC": 0},
    "03": {"TMP": 0, "HUM": 9, "VOC": 17},
    "04": {"TMP": 0, "HUM": 9, "ILL": 17},
    "05": {"TMP": 0, "HUM": 9, "ILL": 17, "VOC": 34},
    "06": {"CO2": 0},
    "07": {"TMP": 0, "HUM": 9, "CO2": 17},
    "08": {"TMP": 0, "HUM": 9, "ILL": 17, "CO2": 34},
    "09": {"TMP": 0, "HUM": 9, "VOC": 17, "CO2": 25},
    "0A": {"TMP": 0, "HUM": 9, "ILL": 17, "VOC": 34, "CO2": 42},
    "0B": {"TMP": 0, "HUM": 9, "TVOC": 17},
    "0C": {"CO2": 0},
    "0D": {"TMP": 0, "HUM": 9, "VOC": 17, "BA": 25},
    "0E": {"TMP": 0, "HUM": 9, "VOC": 17, "CO2": 25, "BA": 33},
    "0F": {"TMP": 0, "HUM": 9, "BAR": 17},
    "10": {"TMP": 0, "HUM": 9, "VOC": 17, "PR": 25},
    "1A": {"TMP": 0, "HUM": 9, "ES": 17},
    "1B": {"TMP": 0, "HUM": 9, "ILL": 17, "ES": 34},
    "1C": {"TMP": 0, "HUM": 9, "ES": 17, "BAR": 19},
    "1D": {"TMP": 0, "HUM": 9, "ILL": 17, "ES": 34, "BAR": 36},
    "20": {"TMP": 0, "HUM": 9, "ILL": 17, "ES": 34},
    "21": {"TMP": 0, "ES": 9},
    "22": {"TMP": 0, "HUM": 9, "ES": 17},
    "23": {"TMP": 0, "ILL": 9, "ES": 26},
    "24": {"ILL": 0, "ES": 17},
}
OUTDOOR = {"20", "21", "22", "23"}

# one raw value for each parameter, and what it reads as
RAW = {
    "TMP": 250,
    "HUM": 100,
    "ILL": 54321,
    "VOC": 125,
    "TVOC": 125,
    "CO2": 125,
    "BAR": 250,
    "PR": 0,
    "BA": 1,
    "BB": 0,
    "ES": 2,
}
OBSERVABLES = {
    "TMP": Observable.TEMPERATURE,
    "HUM": Observable.HUMIDITY,
    "ILL": Observable.ILLUMINATION,
    "VOC": Observable.VOC_CO2_EQUIVALENT,
    "TVOC": Observable.TVOC,
    "CO2": Observable.CO2,
    "BAR": Observable.ATMOSPHERIC_PRESSURE,
    "PR": Observable.OCCUPANCY,
}


def expected_value(type_: str, field: str) -> float | bool:
    if field == "TMP":
        return 10.0 if type_ in OUTDOOR else 25.0  # -40...60 °C or 0...50 °C
    if field == "CO2":
        return 2500.0 if type_ == "0C" else 1000.0  # 0...5000 ppm or 0...2000 ppm
    return {
        "HUM": 50.0,
        "ILL": 54321.0,
        "VOC": 1000.0,
        "TVOC": 575.0,
        "BAR": 850.0,
        "PR": True,
    }[field]


def telegram(type_: str, **raw: int) -> ERP1Telegram:
    layout = LAYOUTS[type_]
    end = max(offset + SIZES[field] for field, offset in layout.items())
    result = ERP1Telegram(RORG.RORG_VLD, bytes(math.ceil(end / 8)), SENDER)
    for field, value in raw.items():
        result.set_bitstring_raw_value(layout[field], SIZES[field], value)
    return result


def decode(type_: str, **raw: int) -> EEPMessage:
    spec = EEP_SPECIFICATIONS[EEP(f"D2-14-{type_}")]
    return EEPHandler(spec).decode(telegram(type_, **raw))


@pytest.mark.parametrize("type_", list(LAYOUTS))
def test_each_parameter_is_read_at_its_offset(type_: str):
    layout = LAYOUTS[type_]
    message = decode(type_, **{field: RAW[field] for field in layout})

    assert {o: v.value for o, v in message.values.items()} == {
        OBSERVABLES[field]: pytest.approx(expected_value(type_, field))
        for field in layout
        if field in OBSERVABLES
    }


@pytest.mark.parametrize("type_", list(LAYOUTS))
def test_each_observable_has_its_entity(type_: str):
    spec = EEP_SPECIFICATIONS[EEP(f"D2-14-{type_}")]
    observables = {OBSERVABLES[f] for f in LAYOUTS[type_] if f in OBSERVABLES}

    assert {e.id for e in spec.entities} == {o.value for o in observables}


@pytest.mark.parametrize(
    ("type_", "field", "value"),
    [
        pytest.param("01", "BA", "Button A pressed", id="button_a"),
        pytest.param("01", "BB", "Button B released", id="button_b"),
        pytest.param("0E", "BA", "Button A pressed", id="button_a_last"),
        pytest.param("1C", "ES", "Low", id="energy_storage_before_barometer"),
        pytest.param("23", "ES", "Low", id="energy_storage_after_illumination"),
    ],
)
def test_buttons_and_energy_storage_are_decoded_but_no_observable(
    type_: str, field: str, value: str
):
    message = decode(type_, **{f: RAW[f] for f in LAYOUTS[type_]})

    assert message.decoded[field].value == value


@pytest.mark.parametrize(
    ("type_", "field", "raw"),
    [
        pytest.param("00", "TMP", 511, id="temperature_error"),
        pytest.param("00", "TMP", 501, id="temperature_reserved"),
        pytest.param("00", "HUM", 255, id="humidity_error"),
        pytest.param("04", "ILL", 131071, id="illumination_error"),
        pytest.param("02", "VOC", 255, id="voc_error"),
        pytest.param("02", "VOC", 251, id="voc_reserved"),
        pytest.param("0B", "TVOC", 255, id="tvoc_error"),
        pytest.param("06", "CO2", 255, id="co2_error"),
        pytest.param("0F", "BAR", 511, id="barometer_error"),
        pytest.param("0F", "BAR", 501, id="barometer_reserved"),
        pytest.param("10", "PR", 2, id="presence_not_detectable"),
        pytest.param("10", "PR", 3, id="presence_detector_error"),
    ],
)
def test_error_and_reserved_values_give_no_reading(type_: str, field: str, raw: int):
    assert OBSERVABLES[field] not in decode(type_, **{field: raw}).values


@pytest.mark.parametrize(
    ("raw", "pressure"),
    [
        pytest.param(0, 600.0, id="lowest"),
        pytest.param(413, 1013.0, id="steps_of_1_hpa"),
        pytest.param(500, 1100.0, id="highest"),
    ],
)
def test_barometer_is_600_to_1100_hpa(raw: int, pressure: float):
    message = decode("0F", BAR=raw)

    assert message.values[Observable.ATMOSPHERIC_PRESSURE].value == pytest.approx(
        pressure
    )
    assert message.values[Observable.ATMOSPHERIC_PRESSURE].unit == "hPa"


@pytest.mark.parametrize(
    ("raw", "occupied"),
    [pytest.param(0, True, id="present"), pytest.param(1, False, id="not_present")],
)
def test_presence_is_occupancy(raw: int, occupied: bool):
    assert decode("10", PR=raw).values[Observable.OCCUPANCY].value is occupied


@pytest.mark.parametrize(
    ("type_", "raw", "temperature"),
    [
        pytest.param("21", 0, -40.0, id="outdoor_lowest"),
        pytest.param("21", 500, 60.0, id="outdoor_highest"),
        pytest.param("1A", 500, 50.0, id="indoor_highest"),
    ],
)
def test_temperature_ranges(type_: str, raw: int, temperature: float):
    value = decode(type_, TMP=raw).values[Observable.TEMPERATURE].value

    assert value == pytest.approx(temperature)


def test_bit_order_of_a_telegram_with_five_parameters():
    # D2-14-0A: temperature 250, humidity 100, illumination 54321, VOC 125, CO2 250
    # = 011111010 01100100 01101010000110001 01111101 11111010 000000
    message = EEPHandler(EEP_SPECIFICATIONS[EEP("D2-14-0A")]).decode(
        ERP1Telegram(RORG.RORG_VLD, bytes.fromhex("7D32350C5F7E80"), SENDER)
    )

    assert {o: v.value for o, v in message.values.items()} == {
        Observable.TEMPERATURE: pytest.approx(25.0),
        Observable.HUMIDITY: pytest.approx(50.0),
        Observable.ILLUMINATION: pytest.approx(54321.0),
        Observable.VOC_CO2_EQUIVALENT: pytest.approx(1000.0),
        Observable.CO2: pytest.approx(2000.0),
    }
