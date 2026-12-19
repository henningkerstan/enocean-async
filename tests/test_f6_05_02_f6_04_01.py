"""Tests for F6-05-02 (smoke detector) and F6-04-01 (key card activated switch)."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
N_MESSAGE = 0x30  # T21 = 1, NU = 1
U_MESSAGE = 0x20  # T21 = 1, NU = 0


def values(eep: str, data: int, status: int = N_MESSAGE) -> dict:
    telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status=status)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)
    return {o: v.value for o, v in message.values.items()}


def entity_ids(eep: str) -> set[str]:
    return {entity.id for entity in EEP_SPECIFICATIONS[EEP(eep)].entities}


# --- F6-05-02 ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(
            0x00,
            {Observable.SMOKE_DETECTED: False, Observable.BATTERY_LOW: False},
            id="alarm_off",
        ),
        pytest.param(
            0x10,
            {Observable.SMOKE_DETECTED: True, Observable.BATTERY_LOW: False},
            id="alarm_on",
        ),
        # the energy message tells nothing about smoke
        pytest.param(0x30, {Observable.BATTERY_LOW: True}, id="energy_low"),
        pytest.param(0x20, {}, id="undefined_status"),
        pytest.param(0x70, {}, id="rocker_data_byte"),
    ],
)
def test_f6_05_02_smoke_and_battery(data: int, expected: dict):
    result = values("F6-05-02", data)

    assert result == expected
    assert all(type(value) is bool for value in result.values())


def test_f6_05_02_entities():
    assert entity_ids("F6-05-02") == {"smoke_detected", "battery_low"}


# --- F6-04-01 ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "status", "expected"),
    [
        pytest.param(
            0x70, N_MESSAGE, {Observable.KEY_CARD_INSERTED: True}, id="inserted"
        ),
        pytest.param(
            0x00, U_MESSAGE, {Observable.KEY_CARD_INSERTED: False}, id="taken_out"
        ),
        pytest.param(0x30, N_MESSAGE, {}, id="other_data_byte"),
    ],
)
def test_f6_04_01_key_card(data: int, status: int, expected: dict):
    assert values("F6-04-01", data, status) == expected


def test_f6_04_01_entities():
    assert entity_ids("F6-04-01") == {"key_card_inserted"}
