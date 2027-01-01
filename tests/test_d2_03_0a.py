"""Tests for D2-03-0A (push button, single button, with battery autonomy)."""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.entity import EntityType

SENDER = EURID("01:02:03:04")
SPEC = EEP_SPECIFICATIONS[EEP("D2-03-0A")]


def telegram(data: str) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_VLD, bytes.fromhex(data), SENDER)


def values(data: str) -> dict:
    message = EEPHandler(SPEC).decode(telegram(data))
    return {o: v.value for o, v in message.values.items()}


# DB1 = battery autonomy (1...100 %), DB0 = button action
@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(
            "6401",
            {Observable.BATTERY_LEVEL: 100.0, Observable.BUTTON_EVENT: "single_press"},
            id="simple_press",
        ),
        pytest.param(
            "0102",
            {
                Observable.BATTERY_LEVEL: 1.0,
                Observable.BUTTON_EVENT: "multi_press",
            },
            id="double_press",
        ),
        pytest.param(
            "3203",
            {
                Observable.BATTERY_LEVEL: 50.0,
                Observable.BUTTON_EVENT: "long_press_start",
            },
            id="long_press",
        ),
        pytest.param(
            "3204",
            {Observable.BATTERY_LEVEL: 50.0, Observable.BUTTON_EVENT: "long_press_end"},
            id="long_press_released",
        ),
        pytest.param(
            "0001",
            {Observable.BUTTON_EVENT: "single_press"},
            id="battery_zero_reserved",
        ),
        pytest.param("6500", {}, id="battery_101_and_action_0_reserved"),
        pytest.param("FF05", {}, id="reserved_values"),
    ],
)
def test_battery_level_and_gesture(data: str, expected: dict):
    assert values(data) == pytest.approx(expected)


async def test_each_telegram_is_one_event_of_the_button():
    observations: list[Observation] = []
    observers = SPEC.create_observers(SENDER, observations.append)
    for data in ("6401", "6401", "6402"):
        message = EEPHandler(SPEC).decode(telegram(data))
        for observer in observers:
            observer.observe(message)
    await asyncio.sleep(0)  # observers emit on the event loop

    assert [
        o.values[Observable.BUTTON_EVENT] for o in observations if o.entity == "button"
    ] == ["single_press", "single_press", "multi_press"]


def test_entities():
    assert {e.id: e.entity_type for e in SPEC.entities} == {
        "button": EntityType.EVENT,
        "battery_level": EntityType.SENSOR,
    }
