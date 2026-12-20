"""Tests for A5-14-01 to A5-14-04 and A5-14-06 (multi-function sensors)."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")

# what each type sends besides the supply voltage
TYPES = {
    "A5-14-01": {Observable.CONTACT_STATE},
    "A5-14-02": {Observable.CONTACT_STATE, Observable.ILLUMINATION},
    "A5-14-03": {Observable.CONTACT_STATE, Observable.VIBRATION},
    "A5-14-04": {
        Observable.CONTACT_STATE,
        Observable.VIBRATION,
        Observable.ILLUMINATION,
    },
    "A5-14-06": {Observable.VIBRATION, Observable.ILLUMINATION},
}


def values(eep: str, data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)
    return {o: v.value for o, v in message.values.items()}


# DB3 = supply voltage (0...250 for 0...5 V), DB2 = illumination (0...250 for 0...1000 lx),
# DB0.3 = LRN bit (1 = data telegram), DB0.1 = vibration, DB0.0 = contact (1 = open);
# a field a type does not have is not used and gives no value
@pytest.mark.parametrize("eep", list(TYPES))
def test_each_type_reads_only_its_own_values(eep: str):
    result = values(eep, "967D000B")

    assert set(result) == {Observable.VOLTAGE} | TYPES[eep]
    assert result[Observable.VOLTAGE] == pytest.approx(3.0)
    if Observable.CONTACT_STATE in result:
        assert result[Observable.CONTACT_STATE] is True
    if Observable.VIBRATION in result:
        assert result[Observable.VIBRATION] is True
    if Observable.ILLUMINATION in result:
        assert result[Observable.ILLUMINATION] == pytest.approx(500.0)


@pytest.mark.parametrize("eep", list(TYPES))
def test_each_value_has_its_entity(eep: str):
    spec = EEP_SPECIFICATIONS[EEP(eep)]
    expected = {"supply_voltage"} | {o.value for o in TYPES[eep] - {Observable.VOLTAGE}}

    assert {e.id for e in spec.entities} == expected


@pytest.mark.parametrize(
    ("data", "is_open", "vibration"),
    [
        pytest.param("96000008", False, False, id="closed"),
        pytest.param("96000009", True, False, id="open"),
        pytest.param("9600000A", False, True, id="closed_vibration"),
    ],
)
def test_contact_and_vibration(data: str, is_open: bool, vibration: bool):
    result = values("A5-14-04", data)

    assert result[Observable.CONTACT_STATE] is is_open
    assert result[Observable.VIBRATION] is vibration


@pytest.mark.parametrize(
    ("raw", "lux"),
    [
        pytest.param(0, 0.0, id="lowest"),
        pytest.param(250, 1000.0, id="highest"),
        pytest.param(251, None, id="over_range"),
        pytest.param(255, None, id="reserved"),
    ],
)
@pytest.mark.parametrize("eep", ["A5-14-02", "A5-14-04", "A5-14-06"])
def test_illumination_range(eep: str, raw: int, lux: float | None):
    result = values(eep, f"96{raw:02X}0008")

    if lux is None:
        assert Observable.ILLUMINATION not in result
    else:
        assert result[Observable.ILLUMINATION] == pytest.approx(lux)


@pytest.mark.parametrize("eep", list(TYPES))
def test_supply_voltage_error_code_gives_no_voltage(eep: str):
    assert Observable.VOLTAGE not in values(eep, "FB000008")
