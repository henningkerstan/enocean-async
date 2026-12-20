"""Tests for the measurement of D2-01: energy in Wh and power in W, whatever unit a device sends."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
HANDLER = EEPHandler(EEP_SPECIFICATIONS[EEP("D2-01-02")])


def measurement(unit: int, value: int) -> dict:
    """CMD 0x7 (actuator measurement response): UN in DB4.7...DB4.5, I/O channel 0, MV in DB3...DB0."""
    data = bytes([0x07, unit << 5]) + value.to_bytes(4, "big")
    message = HANDLER.decode(ERP1Telegram(RORG.RORG_VLD, data, SENDER))
    return {o: (v.value, v.unit) for o, v in message.values.items()}


@pytest.mark.parametrize(
    ("unit", "value", "expected"),
    [
        pytest.param(0, 7200, {Observable.ENERGY: (2.0, "Wh")}, id="ws"),
        pytest.param(1, 5, {Observable.ENERGY: (5.0, "Wh")}, id="wh"),
        pytest.param(2, 3, {Observable.ENERGY: (3000.0, "Wh")}, id="kwh"),
        pytest.param(3, 40, {Observable.POWER: (40.0, "W")}, id="w"),
        pytest.param(4, 2, {Observable.POWER: (2000.0, "W")}, id="kw"),
    ],
)
def test_measurement_is_in_the_unit_of_the_observable(unit: int, value: int, expected):
    assert measurement(unit, value) == pytest.approx(expected)


@pytest.mark.parametrize("unit", [5, 6, 7])
def test_unused_unit_gives_no_value(unit: int):
    assert measurement(unit, 10) == {}
