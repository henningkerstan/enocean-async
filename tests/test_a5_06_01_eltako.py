"""Tests for A5-06-01.ELTAKO (Eltako FAH65S, FHD60SB): the two brightness ranges."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


@pytest.mark.parametrize(
    ("data", "lux"),
    [
        # low range: DB3 holds 0–100 lx as the raw values 0–100
        pytest.param("0000000F", 0.0, id="dark"),
        pytest.param("3200000F", 50.0, id="low_range_50_lx"),
        pytest.param("6400000F", 100.0, id="low_range_100_lx"),
        # high range: DB2 holds 300–30000 lx as the raw values 0–255
        pytest.param("6401000F", 300 + 29700 / 255, id="high_range_first_step"),
        pytest.param("64FF000F", 30000.0, id="high_range_30000_lx"),
    ],
)
def test_illumination_ranges(data: str, lux: float):
    handler = EEPHandler(EEP_SPECIFICATIONS[EEP("A5-06-01", Manufacturer.ELTAKO)])
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)

    message = handler.decode(telegram)

    assert message.values[Observable.ILLUMINATION].value == pytest.approx(lux)


# --- Eltako FHD60SB, captured from a device -----------------------------------------------

# The FAH mode of an FHD60SB (DB0 0x09): DB3 counted 1 lx per step up to 106 while DB2 was
# 0x00; with DB2 set, DB2 gives the brightness and DB3 is not used.


@pytest.mark.parametrize(
    ("data", "lux"),
    [
        pytest.param("00000009", 0.0, id="covered"),
        pytest.param("69000009", 105.0, id="low_range_105_lx"),
        pytest.param("6C030009", 300 + 3 * 29700 / 255, id="high_range_649_lx"),
        pytest.param("70180009", 300 + 24 * 29700 / 255, id="high_range_3095_lx"),
        pytest.param("7AF70009", 300 + 247 * 29700 / 255, id="high_range_29068_lx"),
    ],
)
def test_captured_brightness_of_an_fhd60sb(data: str, lux: float):
    handler = EEPHandler(EEP_SPECIFICATIONS[DEVICE_TYPES["ELTAKO/FHD60SB"].eep])
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)

    message = handler.decode(telegram)

    assert message.values[Observable.ILLUMINATION].value == pytest.approx(lux)


def test_captured_teach_in_of_an_fhd60sb_names_a5_06_01_of_eltako():
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("18080D80"), SENDER)

    assert FourBSTeachInTelegram.from_erp1(telegram).eep == EEP(
        "A5-06-01", Manufacturer.ELTAKO
    )
