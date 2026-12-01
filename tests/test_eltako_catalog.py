"""Tests for the Eltako devices in the catalog and the telegrams Eltako's telegram list gives for them."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")

# the learn telegrams of the Eltako telegram list, by what the actuator is
SHADING = bytes.fromhex("FFF80D80")
DIMMER_OR_RELAY = bytes.fromhex("E0400D80")

NEW_DEVICES = [
    ("FSB61NP", "A5-3F-7F.ELTAKO.FSB"),
    ("FSB71", "A5-3F-7F.ELTAKO.FSB"),
    ("FJ62", "A5-3F-7F.ELTAKO.FSB"),
    ("FJ62NP", "A5-3F-7F.ELTAKO.FSB"),
    ("FHD60SB", "A5-06-01.ELTAKO"),
    ("FB55EB", "A5-07-01"),
    ("FUD61NP", "A5-38-08.ELTAKO"),
    ("FUD71", "A5-38-08.ELTAKO"),
    ("FD62NP", "A5-38-08.ELTAKO"),
    ("FD62NPN", "A5-38-08.ELTAKO"),
    ("FSG71", "A5-38-08.ELTAKO"),
    ("FL62", "A5-38-08.ELTAKO.FSR"),
    ("FL62NP", "A5-38-08.ELTAKO.FSR"),
    ("FR62", "A5-38-08.ELTAKO.FSR"),
    ("FR62NP", "A5-38-08.ELTAKO.FSR"),
    ("FTR55EHB", "A5-10-06.ELTAKO"),
    ("FTK", "D5-00-01"),
    ("FTKE", "F6-10-00.ELTAKO"),
    ("FFTE", "F6-10-00.ELTAKO"),
    ("F2T55EB", "F6-02-01"),
    ("F2ZT55E", "F6-02-01"),
    ("F4T55EB", "F6-02-01"),
    ("FT4F", "F6-02-01"),
    ("FHS2", "F6-02-01"),
    ("FHS4", "F6-02-01"),
    ("FMH2", "F6-02-01"),
    ("FMH2S", "F6-02-01"),
    ("FMH4", "F6-02-01"),
    ("FMH4S", "F6-02-01"),
    ("F1T55E", "F6-01-01"),
    ("F1T80", "F6-01-01"),
    ("FKD", "F6-01-01"),
    ("FMH1W", "F6-01-01"),
    ("FPE-1", "F6-01-01"),
]


@pytest.mark.parametrize(("model", "eep"), NEW_DEVICES)
def test_device_is_listed_with_its_profile(model: str, eep: str):
    device_type = DEVICE_TYPES[f"ELTAKO/{model}"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == EEP(eep)


@pytest.mark.parametrize(
    ("model", "learn_telegram"),
    [
        *((m, SHADING) for m in ("FSB61", "FSB61NP", "FSB71", "FJ62", "FJ62NP")),
        *(
            (m, DIMMER_OR_RELAY)
            for m in (
                *("FUD61NP", "FUD61NPN", "FUD71", "FD62NP", "FD62NPN", "FSG71"),
                *("FSR61", "FLC61NP", "FL62", "FL62NP", "FR62", "FR62NP"),
            )
        ),
    ],
)
def test_actuator_profile_sends_its_learn_telegram(model: str, learn_telegram: bytes):
    spec = EEP_SPECIFICATIONS[DEVICE_TYPES[f"ELTAKO/{model}"].eep]

    assert spec.learn_telegram_payload == learn_telegram


@pytest.mark.parametrize(
    "model",
    [
        *("FSB61", "FAH65S", "FABH65S", "FUD61NPN", "FLD61", "FB65B", "FCO2TS"),
        *("FFG7B", "FTR55ESB", "FT55", "F2T55E", "F4T55E", "FMH8", "FSM60B"),
        *("FWS81", "FNSN55EB", "FSR61", "FSR61NP", "FSR61LN", "FSR61/8", "FLC61NP"),
    ],
)
def test_earlier_entries_keep_their_ids(model: str):
    assert f"ELTAKO/{model}" in DEVICE_TYPES


def test_every_eltako_device_has_a_known_profile_and_a_description():
    for device_type in DEVICE_TYPES.values():
        if device_type.manufacturer != Manufacturer.ELTAKO:
            continue
        assert device_type.eep in EEP_SPECIFICATIONS, device_type.id
        assert device_type.description, device_type.id
        assert not device_type.description.startswith("Eltako"), device_type.id


@pytest.mark.parametrize(
    ("data", "lux"),
    [
        # FAH mode of the FHD60SB: DB3 0..100 lx while DB2 = 0x00, else DB2 300..30000 lx;
        # unlike the FAH65S (0x0F), DB0 is 0x09
        pytest.param("32000009", 50.0, id="low_range"),
        pytest.param("00FF0009", 30000.0, id="high_range_top"),
    ],
)
def test_fhd60sb_brightness(data: str, lux: float):
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    spec = EEP_SPECIFICATIONS[EEP("A5-06-01", Manufacturer.ELTAKO)]

    message = EEPHandler(spec).decode(telegram)

    assert message.values[Observable.ILLUMINATION].value == pytest.approx(lux)
