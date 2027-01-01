"""Tests for the occupancy buttons of A5-08 and A5-10 (button_event) and the occupancy of A5-10-23."""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.entity import EntityType

SENDER = EURID("01:02:03:04")

# the occupancy button in DB0.0 (0 = pressed, 1 = released); DB0.3 = LRN bit (1 = data telegram)
OCC_PROFILES = [
    "A5-08-01",
    "A5-08-02",
    "A5-08-03",
    "A5-10-01",
    "A5-10-05",
    "A5-10-08",
    "A5-10-0C",
    "A5-10-10",
    "A5-10-13",
    "A5-10-16",
    "A5-10-17",
]
# the occupancy button with OED, "occupancy enable/disable" (0 = enabled, 1 = disabled)
OB_PROFILES = [
    "A5-10-18",
    "A5-10-19",
    "A5-10-1A",
    "A5-10-1B",
    "A5-10-1C",
    "A5-10-1D",
    "A5-10-1E",
]


def decode(eep: str, data: str):
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    return EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)


def values(eep: str, data: str) -> dict:
    return {o: v.value for o, v in decode(eep, data).values.items()}


async def observe(eep: str, data: str) -> dict[str, object]:
    """Return the observations of the profile's observers by entity."""
    spec = EEP_SPECIFICATIONS[EEP(eep)]
    observations: list[Observation] = []
    message = decode(eep, data)
    for observer in spec.create_observers(SENDER, observations.append):
        observer.observe(message)
    await asyncio.sleep(0)  # observers emit on the event loop
    return {o.entity: v for o in observations for v in o.values.values()}


@pytest.mark.parametrize("eep", OCC_PROFILES + ["A5-10-1F"])
async def test_a_press_is_reported_on_the_occupancy_button(eep: str):
    observations = await observe(eep, "00000008")

    assert observations["occupancy_button"] == "press_start"


@pytest.mark.parametrize("eep", OCC_PROFILES)
async def test_a_released_button_gives_no_press(eep: str):
    assert Observable.BUTTON_EVENT not in values(eep, "00000009")
    assert "occupancy_button" not in await observe(eep, "00000009")


@pytest.mark.parametrize("eep", OCC_PROFILES)
def test_the_decoded_text_names_both_states(eep: str):
    assert decode(eep, "00000008").decoded["OCC"].value.lower() == "pressed"
    assert decode(eep, "00000009").decoded["OCC"].value.lower() == "released"


# OED and OB: DB0.1 and DB0.0, except for A5-10-19, which has them the other way round
@pytest.mark.parametrize("eep", OB_PROFILES)
@pytest.mark.parametrize(
    ("oed", "ob", "pressed"),
    [
        pytest.param(0, 0, True, id="enabled_pressed"),
        pytest.param(0, 1, False, id="enabled_released"),
        pytest.param(1, 0, False, id="disabled_pressed"),
        pytest.param(1, 1, False, id="disabled_released"),
    ],
)
async def test_the_occupancy_button_counts_only_while_enabled(
    eep: str, oed: int, ob: int, pressed: bool
):
    db0 = 0x08 | (ob << 1 | oed if eep == "A5-10-19" else oed << 1 | ob)
    data = f"000000{db0:02X}"

    assert (values(eep, data).get(Observable.BUTTON_EVENT) == "press_start") is pressed
    assert ("occupancy_button" in await observe(eep, data)) is pressed


# A5-10-1F: UNOCC in DB0.1, OCC in DB0.0, both 0 = pressed
@pytest.mark.parametrize(
    ("db0", "expected"),
    [
        pytest.param(
            0x08,
            {"occupancy_button": "press_start", "unoccupancy_button": "press_start"},
            id="both",
        ),
        pytest.param(0x0A, {"occupancy_button": "press_start"}, id="occupancy"),
        pytest.param(0x09, {"unoccupancy_button": "press_start"}, id="unoccupancy"),
        pytest.param(0x0B, {}, id="none"),
    ],
)
async def test_a5_10_1f_has_two_buttons(db0: int, expected: dict):
    observations = await observe("A5-10-1F", f"000000{db0:02X}")
    buttons = {
        entity: value
        for entity, value in observations.items()
        if entity.endswith("_button")
    }

    assert buttons == expected


@pytest.mark.parametrize(
    ("data", "occupied"),
    [
        pytest.param("00000009", True, id="occupied"),
        pytest.param("00000008", False, id="unoccupied"),
    ],
)
async def test_a5_10_23_reports_occupancy(data: str, occupied: bool):
    assert values("A5-10-23", data)[Observable.OCCUPANCY] is occupied
    assert (await observe("A5-10-23", data))["occupancy"] is occupied


@pytest.mark.parametrize("eep", OCC_PROFILES + OB_PROFILES + ["A5-10-1F"])
def test_the_occupancy_button_is_a_button_entity(eep: str):
    entities = {e.id: e for e in EEP_SPECIFICATIONS[EEP(eep)].entities}

    assert entities["occupancy_button"].observables == {Observable.BUTTON_EVENT}
    assert entities["occupancy_button"].entity_type == EntityType.EVENT


def test_a5_10_1f_has_an_unoccupancy_button_entity():
    entities = {e.id: e for e in EEP_SPECIFICATIONS[EEP("A5-10-1F")].entities}

    assert entities["unoccupancy_button"].observables == {Observable.BUTTON_EVENT}


def test_a5_10_23_has_an_occupancy_entity_and_no_button():
    ids = {e.id for e in EEP_SPECIFICATIONS[EEP("A5-10-23")].entities}

    assert "occupancy" in ids
    assert "occupancy_button" not in ids
