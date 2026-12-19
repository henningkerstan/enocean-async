"""Tests for A5-14-07 and A5-14-08 (dual door contact with lock state)."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def values(eep: str, data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)
    return {o: v.value for o, v in message.values.items()}


# DB3 = supply voltage (0...250 for 0...5 V), DB0.2 = door (1 = open),
# DB0.1 = lock (1 = unlocked), DB0.0 = vibration (A5-14-08 only)
@pytest.mark.parametrize(
    ("data", "voltage", "is_open", "unlocked"),
    [
        pytest.param("96000008", 3.0, False, False, id="closed_locked"),
        pytest.param("FA00000E", 5.0, True, True, id="open_unlocked"),
        pytest.param("0000000C", 0.0, True, False, id="open_locked"),
        pytest.param("FB00000A", None, False, True, id="voltage_error_code"),
    ],
)
@pytest.mark.parametrize("eep", ["A5-14-07", "A5-14-08"])
def test_door_lock_and_supply_voltage(
    eep: str, data: str, voltage: float | None, is_open: bool, unlocked: bool
):
    result = values(eep, data)

    assert result[Observable.CONTACT_STATE] is is_open
    assert result[Observable.UNLOCKED] is unlocked
    if voltage is None:
        assert Observable.VOLTAGE not in result
    else:
        assert result[Observable.VOLTAGE] == pytest.approx(voltage)


@pytest.mark.parametrize(
    ("data", "vibration"),
    [
        pytest.param("96000008", False, id="no_vibration"),
        pytest.param("96000009", True, id="vibration"),
    ],
)
def test_a5_14_08_vibration(data: str, vibration: bool):
    assert values("A5-14-08", data)[Observable.VIBRATION] is vibration


def test_a5_14_07_ignores_the_unused_bit():
    assert Observable.VIBRATION not in values("A5-14-07", "96000009")


@pytest.mark.parametrize(
    ("eep", "entities"),
    [
        ("A5-14-07", {"supply_voltage", "contact_state", "unlocked"}),
        ("A5-14-08", {"supply_voltage", "contact_state", "unlocked", "vibration"}),
    ],
)
def test_entities(eep: str, entities: set[str]):
    assert {e.id for e in EEP_SPECIFICATIONS[EEP(eep)].entities} == entities
