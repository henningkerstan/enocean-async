"""Tests for A5-11-03 (blind status)."""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
SPEC = EEP_SPECIFICATIONS[EEP("A5-11-03")]


def telegram(
    *,
    bsp: int = 0,
    angle_sign: int = 0,
    angle: int = 0,
    pvf: int = 1,
    avf: int = 1,
    es: int = 0,
    ep: int = 0,
    st: int = 0,
    sm: int = 0,
    motp: int = 0,
) -> ERP1Telegram:
    """Build an A5-11-03 data telegram from its fields."""
    data = bytes(
        [
            bsp,
            angle_sign << 7 | angle,
            pvf << 7 | avf << 6 | es << 4 | ep << 2 | st,
            sm << 7 | motp << 6 | 1 << 3,  # LRN bit 1: data telegram
        ]
    )
    return ERP1Telegram(RORG.RORG_4BS, data, SENDER)


def values(
    erp1: ERP1Telegram, config: dict[str, object] | None = None
) -> dict[Observable, object]:
    return {k: v.value for k, v in EEPHandler(SPEC).decode(erp1, config).values.items()}


# --- position -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("motp", "position"),
    [
        pytest.param(0, 70, id="normal_mode_0_is_open"),
        pytest.param(1, 30, id="inverse_mode_0_is_closed"),
    ],
)
def test_position_counts_100_as_open(motp: int, position: int):
    assert values(telegram(bsp=30, motp=motp))[Observable.POSITION] == position


@pytest.mark.parametrize(
    "erp1",
    [
        pytest.param(telegram(bsp=30, pvf=0), id="no_position_flag"),
        pytest.param(telegram(bsp=101), id="beyond_100"),
    ],
)
def test_no_position(erp1: ERP1Telegram):
    assert Observable.POSITION not in values(erp1)


# --- angle --------------------------------------------------------------------------------


def test_angle_scaled_from_the_default_range():
    # 20 steps = 40°, of 0…90° by default
    assert values(telegram(angle=20))[Observable.ANGLE] == 44


def test_negative_angle_scaled_from_the_configured_range():
    config = {"start_angle": -90.0, "end_angle": 90.0}

    # −40° of −90…90°
    assert values(telegram(angle_sign=1, angle=20), config)[Observable.ANGLE] == 28


@pytest.mark.parametrize(
    "erp1",
    [
        pytest.param(telegram(angle=20, avf=0), id="no_angle_flag"),
        pytest.param(telegram(angle=91), id="beyond_180_degrees"),
        pytest.param(telegram(angle_sign=1, angle=20), id="outside_the_range"),
    ],
)
def test_no_angle(erp1: ERP1Telegram):
    assert Observable.ANGLE not in values(erp1)


# --- cover state and error ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("st", "ep", "state"),
    [
        pytest.param(2, 0, "opening", id="opens"),
        pytest.param(3, 1, "closing", id="closes"),
        pytest.param(2, 2, "opening", id="movement_before_end_position"),
        pytest.param(1, 2, "open", id="stopped_fully_open"),
        pytest.param(0, 3, "closed", id="fully_closed_without_status"),
        pytest.param(1, 1, "stopped", id="stopped_between"),
        pytest.param(0, 0, None, id="nothing_available"),
        pytest.param(0, 1, None, id="only_no_end_position_reached"),
    ],
)
def test_cover_state(st: int, ep: int, state: str | None):
    assert values(telegram(st=st, ep=ep)).get(Observable.COVER_STATE) == state


@pytest.mark.parametrize(
    ("es", "error"),
    [
        pytest.param(0, False, id="no_error"),
        pytest.param(1, True, id="end_positions_not_configured"),
        pytest.param(2, True, id="internal_failure"),
        pytest.param(3, None, id="not_used"),
    ],
)
def test_error_level(es: int, error: bool | None):
    assert values(telegram(es=es)).get(Observable.ERROR_LEVEL) == error


# --- entities -----------------------------------------------------------------------------


async def test_each_entity_reports_its_observable():
    observations: list[Observation] = []
    message = EEPHandler(SPEC).decode(telegram(bsp=100, angle=45, es=2, ep=3, st=1))
    for observer in SPEC.create_observers(SENDER, observations.append):
        observer.observe(message)
    await asyncio.sleep(0)  # observers emit on the event loop

    assert {o.entity: v for o in observations for v in o.values.values()} == {
        "position": 0,
        "angle": 100,
        "cover_state": "closed",
        "error_level": True,
    }
