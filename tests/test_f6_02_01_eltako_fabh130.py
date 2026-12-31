"""Tests for the Eltako FABH130, which sends rocker codes for motion (F6-02-01.ELTAKO.FABH130)."""

from fake_esp3 import settle
import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
FABH130 = EEP("F6-02-01.ELTAKO.FABH130")
# RPS status bytes: T21 = 1, NU = 1 with a rocker code and NU = 0 with the release
PRESSED = 0x30
RELEASED = 0x20


def decode(eep: EEP, data: int, status: int) -> EEPMessage:
    telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status=status)
    return EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram)


@pytest.mark.parametrize(
    ("data", "status", "motion"),
    [
        # Eltako's telegram list: 0x70 = motion, 0x00 = no motion
        pytest.param(0x70, PRESSED, True, id="motion"),
        pytest.param(0x00, RELEASED, False, id="no_motion"),
        # the status byte plays no part: a repeated telegram, or an unusual status
        pytest.param(0x70, PRESSED | 0x01, True, id="motion_repeated_once"),
        pytest.param(0x00, RELEASED | 0x02, False, id="no_motion_repeated_twice"),
        pytest.param(0x70, RELEASED, True, id="motion_with_release_status"),
    ],
)
def test_motion(data: int, status: int, motion: bool):
    values = decode(FABH130, data, status).values

    assert {o: v.value for o, v in values.items()} == {Observable.MOTION: motion}
    assert type(values[Observable.MOTION].value) is bool


@pytest.mark.parametrize("data", [0x50, 0x30, 0x10, 0x17])
def test_other_rocker_codes_are_ignored(data: int):
    message = decode(FABH130, data, PRESSED)

    assert message.values == {}
    assert message.decoded == {}


def test_generic_profile_still_reports_a_button():
    decoded = decode(EEP("F6-02-01"), 0x70, PRESSED).decoded

    assert decoded["R1"].value == "b0"
    assert decoded["EB"].value == "pressed"


async def test_motion_is_observed_on_its_entity():
    spec = EEP_SPECIFICATIONS[FABH130]
    observations: list[Observation] = []
    observers = [factory(SENDER, observations.append) for factory in spec.observer_factories]
    for data, status in ((0x70, PRESSED), (0x00, RELEASED)):
        message = decode(FABH130, data, status)
        for observer in observers:
            observer.decode(message)
    await settle()  # observers emit on the event loop

    assert [(o.entity, o.values[Observable.MOTION]) for o in observations] == [
        ("motion", True),
        ("motion", False),
    ]
    assert {e.id for e in spec.entities} == {"motion"}


def test_fabh130_is_listed():
    device_type = DEVICE_TYPES["ELTAKO/FABH130"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == FABH130
