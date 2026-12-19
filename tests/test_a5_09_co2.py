"""Tests for the pure CO2 sensors A5-09-08 and A5-09-09."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def decode(eep: str, data: str) -> EEPMessage:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    return EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)


def values(eep: str, data: str) -> dict:
    return {o: v.value for o, v in decode(eep, data).values.items()}


@pytest.mark.parametrize("eep", ["A5-09-08", "A5-09-09"])
@pytest.mark.parametrize(
    ("data", "co2"),
    [
        pytest.param("00000008", 0.0, id="lowest"),
        pytest.param("00008008", 128 * 2000 / 255, id="middle"),
        pytest.param("0000FF08", 2000.0, id="highest"),
        pytest.param("FFFF00F0", 0.0, id="unused_bits_ignored"),
    ],
)
def test_co2_is_db1_scaled_to_2000_ppm(eep: str, data: str, co2: float):
    assert values(eep, data) == {Observable.CO2: pytest.approx(co2)}


@pytest.mark.parametrize(
    ("data", "power_failure"),
    [
        pytest.param("00008008", "Power failure not detected", id="powered"),
        pytest.param("0000800C", "Power failure detected", id="power_failure"),
    ],
)
def test_a5_09_09_power_failure_is_decoded_but_no_observable(
    data: str, power_failure: str
):
    message = decode("A5-09-09", data)

    assert message.decoded["PFD"].value == power_failure
    assert set(message.values) == {Observable.CO2}
