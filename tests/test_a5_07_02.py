"""Tests for A5-07-02 (occupancy with supply voltage monitor)."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def values(data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP("A5-07-02")]).decode(telegram)
    return {o: v.value for o, v in message.values.items()}


# DB3 = supply voltage (0...250 for 0...5 V), DB0.7 = PIR status (1 = motion detected),
# DB0.3 = LRN bit (1 = data telegram)
@pytest.mark.parametrize(
    ("data", "voltage", "motion"),
    [
        pytest.param("96000088", 3.0, True, id="motion"),
        pytest.param("FA000008", 5.0, False, id="uncertain"),
        pytest.param("00000088", 0.0, True, id="lowest_voltage"),
        pytest.param("FB000088", None, True, id="voltage_error_code"),
    ],
)
def test_motion_and_supply_voltage(data: str, voltage: float | None, motion: bool):
    result = values(data)

    assert result[Observable.MOTION] is motion
    if voltage is None:
        assert Observable.VOLTAGE not in result
    else:
        assert result[Observable.VOLTAGE] == pytest.approx(voltage)


def test_pir_status_is_one_bit():
    # unlike A5-07-01, whose PIR status is DB1 (128...255 = on), DB1 is not used
    assert values("9600FF08")[Observable.MOTION] is False


def test_entities():
    spec = EEP_SPECIFICATIONS[EEP("A5-07-02")]

    assert {e.id for e in spec.entities} == {"supply_voltage", "motion"}
