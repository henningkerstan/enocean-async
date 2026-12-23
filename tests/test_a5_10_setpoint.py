"""Tests for the set point of the A5-10 room operating panels: the position of the dial in %."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")

# the profiles whose set point is the generic dial position (Min ... Max+, no unit)
SETPOINT_PROFILES = [
    "A5-10-01",
    "A5-10-02",
    "A5-10-03",
    "A5-10-04",
    "A5-10-05",
    "A5-10-06",
    "A5-10-0A",
    "A5-10-10",
    "A5-10-11",
    "A5-10-12",
    "A5-10-15",
    "A5-10-16",
    "A5-10-1F",
    "A5-10-20",
    "A5-10-21",
    "A5-10-22",
    "A5-10-23",
]


def values(eep: str, data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)
    return {o: v.value for o, v in message.values.items()}


# A5-10-01: SP in DB2 (8 bit); DB0.3 = LRN bit (1 = data telegram), DB0.0 = occupancy released
@pytest.mark.parametrize(
    ("raw", "percent"),
    [
        pytest.param(0, 0.0, id="minimum"),
        pytest.param(128, 128 / 255 * 100, id="middle"),
        pytest.param(255, 100.0, id="maximum"),
    ],
)
def test_8_bit_setpoint_is_the_dial_position(raw: int, percent: float):
    assert values("A5-10-01", f"00{raw:02X}0009")[Observable.SETPOINT] == pytest.approx(
        percent
    )


# A5-10-15: SP in DB2.7...DB2.2 (6 bit)
@pytest.mark.parametrize(
    ("raw", "percent"),
    [
        pytest.param(0, 0.0, id="minimum"),
        pytest.param(21, 21 / 63 * 100, id="a_third"),
        pytest.param(63, 100.0, id="maximum"),
    ],
)
def test_6_bit_setpoint_is_the_dial_position(raw: int, percent: float):
    assert values("A5-10-15", f"00{raw << 2:02X}0008")[
        Observable.SETPOINT
    ] == pytest.approx(percent)


@pytest.mark.parametrize("eep", SETPOINT_PROFILES)
def test_setpoint_entity(eep: str):
    entities = {e.id: e for e in EEP_SPECIFICATIONS[EEP(eep)].entities}

    assert entities["setpoint"].observables == {Observable.SETPOINT}
    assert Observable.SETPOINT.unit == "%"


# A5-10-1F: SP in DB2, TMP in DB1 (255...0 for 0...40 °C); DB0.6 = TMP_F, DB0.5 = SP_F,
# DB0.4 = FAN_F (1 = present), DB0.3 = LRN bit, DB0.1 and DB0.0 = buttons released
@pytest.mark.parametrize(
    ("db0", "setpoint", "temperature"),
    [
        pytest.param(0x7B, True, True, id="both_present"),
        pytest.param(0x5B, False, True, id="setpoint_absent"),
        pytest.param(0x3B, True, False, id="temperature_absent"),
        pytest.param(0x1B, False, False, id="both_absent"),
    ],
)
def test_a5_10_1f_reports_setpoint_and_temperature_only_while_present(
    db0: int, setpoint: bool, temperature: bool
):
    result = values("A5-10-1F", f"0080FF{db0:02X}")

    assert (Observable.SETPOINT in result) is setpoint
    assert (Observable.TEMPERATURE in result) is temperature
    if setpoint:
        assert result[Observable.SETPOINT] == pytest.approx(128 / 255 * 100)
    if temperature:
        assert result[Observable.TEMPERATURE] == pytest.approx(0.0)


# A5-10-20 and 21: SP in DB3; DB0.6...DB0.5 = SPM, DB0.4 = BATT (1 = change needed),
# DB0.3 = LRN bit
@pytest.mark.parametrize("eep", ["A5-10-20", "A5-10-21"])
@pytest.mark.parametrize(
    ("spm", "in_use"),
    [
        pytest.param(0, True, id="room_temperature_by_setpoint"),
        pytest.param(1, False, id="frost_protection"),
        pytest.param(2, False, id="automatic_control"),
        pytest.param(3, False, id="reserved"),
    ],
)
def test_setpoint_counts_only_in_setpoint_mode_0(eep: str, spm: int, in_use: bool):
    result = values(eep, f"FF0000{0x08 | spm << 5:02X}")

    assert (result.get(Observable.SETPOINT) == pytest.approx(100.0)) is in_use


@pytest.mark.parametrize("eep", ["A5-10-20", "A5-10-21"])
@pytest.mark.parametrize(
    ("spm", "text"),
    [
        (0, "Room temperature defined by SP"),
        (1, "Frost protection"),
        (2, "Automatic control"),
        (3, "Unknown(3)"),
    ],
)
def test_setpoint_mode_is_decoded_with_the_texts_of_the_profile(
    eep: str, spm: int, text: str
):
    telegram = ERP1Telegram(
        RORG.RORG_4BS, bytes.fromhex(f"FF0000{0x08 | spm << 5:02X}"), SENDER
    )
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)

    assert message.decoded["SPM"].value == text


@pytest.mark.parametrize("eep", ["A5-10-20", "A5-10-21"])
@pytest.mark.parametrize(("db0", "low"), [(0x18, True), (0x08, False)])
def test_battery_low(eep: str, db0: int, low: bool):
    assert values(eep, f"000000{db0:02X}")[Observable.BATTERY_LOW] is low


@pytest.mark.parametrize("eep", ["A5-10-20", "A5-10-21"])
def test_battery_low_entity(eep: str):
    ids = {e.id for e in EEP_SPECIFICATIONS[EEP(eep)].entities}

    assert "battery_low" in ids
