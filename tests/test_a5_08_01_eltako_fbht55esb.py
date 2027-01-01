"""Tests for the Eltako FBHT55ESB (A5-08-01.ELTAKO.FBHT55ESB and its A5-07-01 protocol)."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
FBHT55ESB = EEP("A5-08-01.ELTAKO.FBHT55ESB")


def values(eep: EEP, data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


# The telegrams below were captured from an FBHT55ESB on 2026-12-07.


@pytest.mark.parametrize(
    ("data", "voltage", "lux", "temperature", "motion"),
    [
        # protocol "A5-08-01 FBH" (factory setting): DB0 0x0D motion, 0x0F no motion
        pytest.param("93005A0D", 2.94, 0.0, 17.65, True, id="fbh_motion"),
        pytest.param("99005E0F", 3.06, 0.0, 18.43, False, id="fbh_no_motion"),
        pytest.param("9C175F0D", 3.12, 46.0, 18.63, True, id="fbh_motion_with_torch"),
        # protocol "A5-08-01 EnOcean": DB0 0x08 motion, 0x0A no motion
        pytest.param("97006508", 3.02, 0.0, 19.8, True, id="enocean_motion"),
        pytest.param("9B00650A", 3.1, 0.0, 19.8, False, id="enocean_no_motion"),
    ],
)
def test_captured_telegrams_of_an_fbht55esb(
    data: str, voltage: float, lux: float, temperature: float, motion: bool
):
    decoded = values(FBHT55ESB, data)

    assert decoded[Observable.VOLTAGE] == pytest.approx(voltage, abs=0.01)
    assert decoded[Observable.ILLUMINATION] == pytest.approx(lux)
    assert decoded[Observable.TEMPERATURE] == pytest.approx(temperature, abs=0.01)
    assert decoded[Observable.MOTION] is motion


def test_no_occupancy_button_is_reported():
    # protocol "A5-08-01 EnOcean" leaves DB0.0 at 0, which A5-08-01 reads as "pressed"
    assert Observable.BUTTON_EVENT not in values(FBHT55ESB, "97006508")
    assert values(EEP("A5-08-01"), "97006508")[Observable.BUTTON_EVENT] == "press_start"


def test_the_eltako_variant_of_a5_08_01_has_no_temperature():
    assert Observable.TEMPERATURE not in values(
        EEP("A5-08-01", Manufacturer.ELTAKO), "93005A0D"
    )


def test_entities():
    entities = {entity.id for entity in EEP_SPECIFICATIONS[FBHT55ESB].entities}

    assert entities == {"supply_voltage", "illumination", "temperature", "motion"}


def test_captured_teach_in_names_a5_08_01_of_eltako():
    # the learning mode maps it to A5-08-01.ELTAKO without temperature: the catalog entry is
    # chosen by hand
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("20080D85"), SENDER)

    assert FourBSTeachInTelegram.from_erp1(telegram).eep == EEP(
        "A5-08-01", Manufacturer.ELTAKO
    )


@pytest.mark.parametrize(
    ("device_type_id", "eep"),
    [
        ("ELTAKO/FBHT55ESB", FBHT55ESB),
        ("ELTAKO/FBHT55ESB/A5-07-01", EEP("A5-07-01")),
    ],
)
def test_fbht55esb_is_listed(device_type_id: str, eep: EEP):
    device_type = DEVICE_TYPES[device_type_id]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == eep


@pytest.mark.parametrize(
    ("data", "motion"),
    [
        # protocol "A5-07-01 TF": DB1 0xC8 motion, 0x00 no motion
        pytest.param("0000C808", True, id="tf_motion"),
        pytest.param("00000008", False, id="tf_no_motion"),
    ],
)
def test_captured_tf_protocol_of_an_fbht55esb(data: str, motion: bool):
    eep = DEVICE_TYPES["ELTAKO/FBHT55ESB/A5-07-01"].eep

    assert values(eep, data) == {Observable.MOTION: motion}


def test_captured_tf_teach_in_names_a5_07_01_of_eltako():
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("1C080D80"), SENDER)

    assert FourBSTeachInTelegram.from_erp1(telegram).eep == EEP(
        "A5-07-01", Manufacturer.ELTAKO
    )
