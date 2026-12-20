"""Tests for A5-12 (automated meter reading)."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def decode(eep: str, data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)
    return {
        observable: (value.value, value.unit)
        for observable, value in message.values.items()
    }


@pytest.mark.parametrize(
    ("data", "energy"),
    [
        pytest.param("00303908", 12_345_000.0, id="divisor_1"),
        pytest.param("00303909", 1_234_500.0, id="divisor_10"),
        pytest.param("00303709", 1_234_300.0, id="divisor_10_exact_in_wh"),
        pytest.param("0030390A", 123_450.0, id="divisor_100"),
        pytest.param("0030390B", 12_345.0, id="divisor_1000"),
        pytest.param("00000009", 0.0, id="nothing_counted_yet"),
    ],
)
def test_a5_12_01_cumulative_value_is_in_kwh(data: str, energy: float):
    """The profile gives the meter reading in kWh; the observable is in Wh, exactly."""
    values = decode("A5-12-01", data)

    assert values == {Observable.ENERGY: (energy, "Wh")}


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("00006419", id="tariff_1"),
        pytest.param("000064F9", id="tariff_15"),
    ],
)
def test_a5_12_01_reading_of_another_tariff_is_not_the_energy(data: str):
    """A reading of another tariff would overwrite the one of tariff 0."""
    assert decode("A5-12-01", data) == {}


@pytest.mark.parametrize(
    ("data", "power"),
    [
        pytest.param("0000640C", 100.0, id="tariff_0"),
        pytest.param("0000641C", 100.0, id="while_tariff_1_is_active"),
        pytest.param("0030390D", 1234.5, id="divisor_10"),
    ],
)
def test_a5_12_01_current_value(data: str, power: float):
    values = decode("A5-12-01", data)

    assert values == {Observable.POWER: (pytest.approx(power), "W")}


@pytest.mark.parametrize(
    ("eep", "data", "expected"),
    [
        pytest.param(
            "A5-12-00",
            "00303909",
            {Observable.COUNTER: (pytest.approx(1234.5), None)},
            id="counter",
        ),
        pytest.param(
            "A5-12-00",
            "0030390D",
            {Observable.COUNTER_RATE: (pytest.approx(1234.5), "1/s")},
            id="counter_rate",
        ),
        pytest.param(
            "A5-12-02",
            "00303909",
            {Observable.GAS_VOLUME: (pytest.approx(1234.5), "m³")},
            id="gas_volume",
        ),
        pytest.param(
            "A5-12-02",
            "0030390D",
            {Observable.GAS_FLOW: (pytest.approx(1234.5), "L/s")},
            id="gas_flow",
        ),
        pytest.param(
            "A5-12-03",
            "00303909",
            {Observable.WATER_VOLUME: (pytest.approx(1234.5), "m³")},
            id="water_volume",
        ),
        pytest.param(
            "A5-12-03",
            "0030390D",
            {Observable.WATER_FLOW: (pytest.approx(1234.5), "L/s")},
            id="water_flow",
        ),
    ],
)
def test_other_meters_report_their_values_as_the_profile_gives_them(
    eep: str, data: str, expected: dict
):
    assert decode(eep, data) == expected


@pytest.mark.parametrize(
    ("eep", "data"),
    [
        pytest.param("A5-12-00", "00006419", id="counter_of_channel_1"),
        pytest.param("A5-12-00", "000064F9", id="counter_of_channel_15"),
        pytest.param("A5-12-00", "0000641D", id="counter_rate_of_channel_1"),
        pytest.param("A5-12-02", "00006419", id="gas_volume_of_tariff_1"),
        pytest.param("A5-12-02", "000064F9", id="gas_volume_of_tariff_15"),
        pytest.param("A5-12-03", "00006419", id="water_volume_of_tariff_1"),
        pytest.param("A5-12-03", "000064F9", id="water_volume_of_tariff_15"),
    ],
)
def test_reading_of_another_channel_or_tariff_is_not_reported(eep: str, data: str):
    """Another channel or tariff would overwrite the reading of channel or tariff 0."""
    assert decode(eep, data) == {}


@pytest.mark.parametrize(
    ("eep", "expected"),
    [
        pytest.param(
            "A5-12-02",
            {Observable.GAS_FLOW: (pytest.approx(100.0), "L/s")},
            id="gas_flow",
        ),
        pytest.param(
            "A5-12-03",
            {Observable.WATER_FLOW: (pytest.approx(100.0), "L/s")},
            id="water_flow",
        ),
    ],
)
def test_current_value_is_reported_while_another_tariff_is_active(
    eep: str, expected: dict
):
    assert decode(eep, "0000641C") == expected


# --- Eltako FASWZ-16A, captured from a device ----------------------------------------------

# An FASWZ-16A sends its consumption reading (DB0 0x09), its reading of delivered energy
# (0x19, as its manual names it; the tariff bit marks the direction) and its power (0x0C).


def test_faswz_is_listed_with_a5_12_01():
    device_type = DEVICE_TYPES["ELTAKO/FASWZ-16A"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == EEP("A5-12-01")


@pytest.mark.parametrize(
    ("data", "values"),
    [
        pytest.param(
            "00000109", {Observable.ENERGY: (100.0, "Wh")}, id="consumption_0.1_kwh"
        ),
        pytest.param(
            "00000209", {Observable.ENERGY: (200.0, "Wh")}, id="consumption_0.2_kwh"
        ),
        pytest.param("0004E50C", {Observable.POWER: (1253.0, "W")}, id="power_1253_w"),
        pytest.param("0000000C", {Observable.POWER: (0.0, "W")}, id="power_0_w"),
        # the reading of delivered energy is not reported yet
        pytest.param("00000019", {}, id="delivery"),
    ],
)
def test_captured_telegrams_of_a_faswz(data: str, values: dict):
    profile = str(DEVICE_TYPES["ELTAKO/FASWZ-16A"].eep)

    assert decode(profile, data) == values


def test_captured_teach_in_of_a_faswz_names_a5_12_01_of_eltako():
    telegram = ERP1Telegram(
        RORG.RORG_4BS, bytes.fromhex("48080D80"), EURID("05:A1:19:FC")
    )

    assert FourBSTeachInTelegram.from_erp1(telegram).eep == EEP(
        "A5-12-01", Manufacturer.ELTAKO
    )
