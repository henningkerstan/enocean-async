"""Tests for A5-11-02 (temperature controller output)."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
SPEC = EEP_SPECIFICATIONS[EEP("A5-11-02")]


def decode(
    *,
    cvar: int = 0,
    fan: int = 0,
    asp: int = 0,
    alarm: int = 0,
    mode: int = 1,
    state: int = 0,
    hold_off: int = 0,
    occupancy: int = 0,
) -> EEPMessage:
    """Decode an A5-11-02 data telegram built from its fields."""
    # LRN bit 1: data telegram
    db0 = alarm << 7 | mode << 5 | state << 4 | 1 << 3 | hold_off << 2 | occupancy
    data = bytes([cvar, fan, asp, db0])
    return EEPHandler(SPEC).decode(ERP1Telegram(RORG.RORG_4BS, data, SENDER))


@pytest.mark.parametrize(("raw", "percent"), [(0, 0), (51, 20), (255, 100)])
def test_output_value(raw: int, percent: float) -> None:
    value = decode(cvar=raw).values[Observable.OUTPUT_VALUE]
    assert value.value == pytest.approx(percent)
    assert value.unit == "%"


@pytest.mark.parametrize(("raw", "celsius"), [(0, 0), (105, 21.08), (255, 51.2)])
def test_temperature_setpoint(raw: int, celsius: float) -> None:
    value = decode(asp=raw).values[Observable.TEMPERATURE_SETPOINT]
    assert value.value == pytest.approx(celsius, abs=0.01)
    assert value.unit == "°C"


@pytest.mark.parametrize(
    ("raw", "stage"),
    [
        (0, "0"),
        (1, "1"),
        (2, "2"),
        (3, "3"),
        (16, "0"),
        (17, "1"),
        (18, "2"),
        (19, "3"),
    ],
)
def test_fan_stage(raw: int, stage: str) -> None:
    assert decode(fan=raw).values[Observable.FAN_STAGE].value == stage


@pytest.mark.parametrize("raw", [4, 15, 20, 254, 255])
def test_no_fan_stage(raw: int) -> None:
    """A value that is not defined, or "not available" (255), gives no fan stage."""
    assert Observable.FAN_STAGE not in decode(fan=raw).values


def test_fan_stage_entity_declares_what_its_field_can_give() -> None:
    entity = next(e for e in SPEC.entities if e.id == "fan_stage")
    given = {
        message.values[Observable.FAN_STAGE].value
        for message in (decode(fan=raw) for raw in range(256))
        if Observable.FAN_STAGE in message.values
    }
    assert set(entity.possible_values(Observable.FAN_STAGE)) == given


def test_manual_and_automatic_fan_differ_in_decoded() -> None:
    assert decode(fan=2).decoded["FAN"].value == "Stage 2, manual"
    assert decode(fan=18).decoded["FAN"].value == "Stage 2, automatic"


@pytest.mark.parametrize(("raw", "error"), [(0, False), (1, True)])
def test_error_level(raw: int, error: bool) -> None:
    assert decode(alarm=raw).values[Observable.ERROR_LEVEL].value is error


@pytest.mark.parametrize(("raw", "mode"), [(1, "heat"), (2, "cool"), (3, "off")])
def test_hvac_mode(raw: int, mode: str) -> None:
    assert decode(mode=raw).values[Observable.HVAC_MODE].value == mode


def test_undefined_hvac_mode_gives_no_value() -> None:
    assert Observable.HVAC_MODE not in decode(mode=0).values


@pytest.mark.parametrize(
    ("raw", "mode"),
    [(0, "occupied"), (1, "unoccupied"), (2, "standby"), (3, "frost_protection")],
)
def test_occupancy_mode(raw: int, mode: str) -> None:
    assert decode(occupancy=raw).values[Observable.OCCUPANCY_MODE].value == mode


def test_override_and_hold_off_are_only_decoded() -> None:
    plain, both = decode(), decode(state=1, hold_off=1)
    assert both.decoded["CST"].value == "Override"
    assert both.decoded["ERH"].value == "Energy hold-off or dew point"
    assert {k: v.value for k, v in both.values.items()} == {
        k: v.value for k, v in plain.values.items()
    }
