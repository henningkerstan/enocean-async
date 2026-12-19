"""Tests for A5-04: A5-04-02/03 with telegrams of an Eltako FTFSB, and A5-04-04."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def decode(eep: EEP, data: str) -> EEPMessage:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    return EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram)


# --- A5-04-03: the telegram type in DB0.0 (EEP 2.6.8) -------------------------------------


@pytest.mark.parametrize(
    ("data", "telegram_type"),
    [
        pytest.param("6D022109", "Event triggered", id="db0_bit0_set"),
        pytest.param("6D022108", "Heartbeat", id="db0_bit0_clear"),
        pytest.param("6D02210A", "Heartbeat", id="db0_bit1_is_not_the_type"),
    ],
)
def test_telegram_type_is_db0_bit_0(data: str, telegram_type: str):
    assert decode(EEP("A5-04-03"), data).decoded["TTP"].value == telegram_type


# --- A5-04-04: 12-bit temperature, steps of 0.5 % and 0.1 K ----------------------------------


def values(eep: str, data: str) -> dict:
    message = decode(EEP(eep), data)
    return {observable: value.value for observable, value in message.values.items()}


@pytest.mark.parametrize(
    ("data", "humidity", "temperature"),
    [
        pytest.param("00000008", 0.0, -40.0, id="lowest"),
        pytest.param("64025808", 50.0, 20.0, id="middle"),
        pytest.param("C7063F08", 99.5, 119.9, id="highest"),
        # the temperature starts at offset 12, as corrected in version 1.1 of the profile
        pytest.param("00040008", 0.0, 62.4, id="temperature_bit_10"),
        pytest.param("00F25808", 0.0, 20.0, id="unused_bits_ignored"),
    ],
)
def test_a5_04_04_humidity_and_temperature(
    data: str, humidity: float, temperature: float
):
    assert values("A5-04-04", data) == {
        Observable.HUMIDITY: pytest.approx(humidity),
        Observable.TEMPERATURE: pytest.approx(temperature),
    }


def test_a5_04_04_reserved_values_are_no_readings():
    # humidity 200 and temperature 1600 are reserved
    assert values("A5-04-04", "C8064008") == {}


# --- Eltako FTFSB, captured from a device on 2026-12-08 ------------------------------------

# A device of production week 14/25 or later, its protocol set in a menu: "A5-04-02 Eltako"
# (factory, DB0 0x0F), "A5-04-02 EnOcean" (DB0 0x0A) and "A5-04-03 EnOcean". A reading came
# 1.1 s after each teach-in, then on a 2-minute grid when the values changed.


@pytest.mark.parametrize(
    ("device_type_id", "data", "humidity", "temperature"),
    [
        pytest.param("ELTAKO/FTFSB", "0057810F", 34.8, 21.28, id="a5_04_02_eltako"),
        pytest.param(
            "ELTAKO/FTFSB", "0089860F", 54.8, 22.88, id="a5_04_02_eltako_breath"
        ),
        pytest.param("ELTAKO/FTFSB", "007B880A", 49.2, 23.52, id="a5_04_02_enocean"),
        pytest.param("ELTAKO/FTFSB/A5-04-03", "6D022109", 42.75, 22.62, id="a5_04_03"),
        pytest.param(
            "ELTAKO/FTFSB/A5-04-03", "88022E09", 53.33, 23.64, id="a5_04_03_breath"
        ),
    ],
)
def test_captured_readings_of_an_ftfsb(
    device_type_id: str, data: str, humidity: float, temperature: float
):
    message = decode(DEVICE_TYPES[device_type_id].eep, data)
    values = {observable: value.value for observable, value in message.values.items()}

    assert values == {
        Observable.HUMIDITY: pytest.approx(humidity, abs=0.01),
        Observable.TEMPERATURE: pytest.approx(temperature, abs=0.01),
    }


@pytest.mark.parametrize(
    ("data", "profile"),
    [
        pytest.param("10100D87", "A5-04-02", id="a5_04_02_eltako"),
        pytest.param("10100D80", "A5-04-02", id="a5_04_02_enocean"),
        pytest.param("10180D80", "A5-04-03", id="a5_04_03"),
    ],
)
def test_captured_teach_ins_of_an_ftfsb(data: str, profile: str):
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)

    assert FourBSTeachInTelegram.from_erp1(telegram).eep == EEP(
        profile, Manufacturer.ELTAKO
    )
