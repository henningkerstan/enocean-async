"""Tests for the Eltako FSM60B with the jumper on position 1 or 2 (F6-02-01.ELTAKO.FSM60B)."""

from fake_esp3 import settle
import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
FSM60B = EEP("F6-02-01.ELTAKO.FSM60B")
# RPS status bytes: T21 = 1, NU = 1 with a rocker code and NU = 0 with the release
PRESSED = 0x30
RELEASED = 0x20


def values(data: int, status: int) -> dict:
    telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status=status)
    message = EEPHandler(EEP_SPECIFICATIONS[FSM60B]).decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


# The telegrams below were captured from an FSM60B with its probe FWS60 on 2026-12-07.


@pytest.mark.parametrize(
    ("data", "status", "water"),
    [
        pytest.param(0x10, PRESSED, True, id="position_1_water"),
        pytest.param(0x00, RELEASED, False, id="position_1_dry"),
        pytest.param(0x70, PRESSED, True, id="position_2_water"),
        pytest.param(0x50, PRESSED, False, id="position_2_dry"),
    ],
)
def test_captured_telegrams_of_an_fsm60b(data: int, status: int, water: bool):
    assert values(data, status) == {Observable.WATER_DETECTED: water}


@pytest.mark.parametrize("data", [0x30, 0x15, 0x37])
def test_other_rocker_codes_give_nothing(data: int):
    assert values(data, PRESSED) == {}


def test_water_is_a_boolean():
    assert values(0x10, PRESSED)[Observable.WATER_DETECTED] is True


def test_fsm60b_is_listed_with_the_rocker_code_mode():
    device_type = DEVICE_TYPES["ELTAKO/FSM60B/F6-02-01"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == FSM60B


def test_entity_is_the_water_sensor():
    (entity,) = EEP_SPECIFICATIONS[FSM60B].entities

    assert entity.id == "water_detected"
    assert entity.observables == frozenset({Observable.WATER_DETECTED})


async def observe(telegrams: list[tuple[int, int]]) -> list[bool]:
    spec = EEP_SPECIFICATIONS[FSM60B]
    observations: list[Observation] = []
    observers = [factory(SENDER, observations.append) for factory in spec.observer_factories]
    for data, status in telegrams:
        telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status=status)
        message = EEPHandler(spec).decode(telegram)
        for observer in observers:
            observer.decode(message)
    await settle()  # observers emit on the event loop
    return [o.values[Observable.WATER_DETECTED] for o in observations]


@pytest.mark.parametrize(
    ("telegrams", "water"),
    [
        # position 1, a press of the LRN button with the probe dry: 00, 10, 00
        pytest.param(
            [(0x00, RELEASED), (0x10, PRESSED), (0x00, RELEASED)],
            [False, True, False],
            id="position_1_lrn",
        ),
        # position 2, a press of the LRN button with the probe dry: 70, 50
        pytest.param(
            [(0x70, PRESSED), (0x50, PRESSED)], [True, False], id="position_2_lrn"
        ),
    ],
)
async def test_captured_lrn_press_is_observed_as_water_for_a_moment(
    telegrams: list[tuple[int, int]], water: list[bool]
):
    assert await observe(telegrams) == water


def test_generic_f6_02_01_still_reports_a_button():
    telegram = ERP1Telegram(RORG.RORG_RPS, bytes([0x10]), SENDER, status=PRESSED)

    decoded = EEPHandler(EEP_SPECIFICATIONS[EEP("F6-02-01")]).decode(telegram).decoded

    assert (decoded["R1"].value, decoded["EB"].value) == ("a1", "pressed")
