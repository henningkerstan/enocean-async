"""Tests for F6-02-03 (light control) and F6-03-01/02 (rocker switch, 4 rocker)."""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.observers.button import F6_02_01_02_ButtonObserver

SENDER = EURID("01:02:03:04")

# status of F6-03: T21 = 0; NU = 1 for an N-message, 0 for a U-message
N_MESSAGE = 0x10
U_MESSAGE = 0x00
# status of F6-02: T21 = 1
F6_02_N_MESSAGE = 0x30
F6_02_U_MESSAGE = 0x20


async def events(eep: str, *telegrams: tuple[int, int]) -> list[tuple[str, str]]:
    """The button events (entity, event) for telegrams of (data, status), in order."""
    spec = EEP_SPECIFICATIONS[EEP(eep)]
    observations: list[Observation] = []
    observer = F6_02_01_02_ButtonObserver(
        device_address=SENDER, on_observation=observations.append
    )
    handler = EEPHandler(spec)
    try:
        for data, status in telegrams:
            telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status)
            observer.decode(handler.decode(telegram))
            await asyncio.sleep(0)
    finally:
        observer.stop()
    return [(o.entity, o.values[Observable.BUTTON_EVENT]) for o in observations]


# --- F6-02-03 -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "button"),
    [
        pytest.param(0x30, "a0", id="automatic_mode"),
        pytest.param(0x10, "a1", id="manual_mode_toggle"),
        pytest.param(0x70, "b0", id="dim_up"),
        pytest.param(0x50, "b1", id="dim_down"),
    ],
)
async def test_f6_02_03_codes_are_buttons(data: int, button: str):
    assert await events(
        "F6-02-03", (data, F6_02_N_MESSAGE), (0x00, F6_02_U_MESSAGE)
    ) == [(button, "pressed"), (button, "clicked")]


# --- F6-03-01 and F6-03-02 ----------------------------------------------------------------


@pytest.mark.parametrize("eep", ["F6-03-01", "F6-03-02"])
@pytest.mark.parametrize(
    ("data", "button"),
    [
        pytest.param(0x10, "a1", id="a1"),
        pytest.param(0x30, "a0", id="a0"),
        pytest.param(0x50, "b1", id="b1"),
        pytest.param(0x70, "b0", id="b0"),
        pytest.param(0x90, "c1", id="c1"),
        pytest.param(0xB0, "c0", id="c0"),
        pytest.param(0xD0, "d1", id="d1"),
        pytest.param(0xF0, "d0", id="d0"),
    ],
)
async def test_f6_03_each_button(eep: str, data: int, button: str):
    assert await events(eep, (data, N_MESSAGE), (0x00, U_MESSAGE)) == [
        (button, "pressed"),
        (button, "clicked"),
    ]


async def test_f6_03_second_action():
    # R1 = d1 (6), EB = 1, R2 = a0 (1), SA = 1: 110 1 001 1
    assert await events("F6-03-01", (0xD3, N_MESSAGE), (0x00, U_MESSAGE)) == [
        ("d1", "pressed"),
        ("a0", "pressed"),
        ("d1", "clicked"),
        ("a0", "clicked"),
    ]


async def test_f6_03_pressed_u_message_tells_no_button():
    # 3 buttons pressed: R1 = 2, EB = 1, which an N-message would read as b1
    assert await events("F6-03-01", (0x50, U_MESSAGE)) == []


async def test_f6_03_u_message_release_ends_the_press():
    assert await events(
        "F6-03-01", (0x90, N_MESSAGE), (0x30, U_MESSAGE), (0x00, U_MESSAGE)
    ) == [("c1", "pressed"), ("c1", "clicked")]


def test_f6_03_entities_are_the_eight_buttons():
    spec = EEP_SPECIFICATIONS[EEP("F6-03-01")]
    buttons = {
        e.id for e in spec.entities if e.observables == {Observable.BUTTON_EVENT}
    }

    assert buttons == {"a0", "a1", "b0", "b1", "c0", "c1", "d0", "d1"}
