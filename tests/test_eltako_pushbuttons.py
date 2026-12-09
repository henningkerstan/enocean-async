"""Tests for the Eltako pushbuttons and hand-held transmitters in the device catalog (F6-02-01).

Also the presence telegram (A5-07-01) the learn button of the F6T55EB sends.
"""

import pytest

from enocean_async import EEP, EURID, BaseAddress, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
PRESSED = 0x30
RELEASED = 0x20


@pytest.mark.parametrize("model", ["FT55", "F2T55E", "F4T55E", "FMH8", "F6T55EB"])
def test_pushbutton_is_listed_with_f6_02_01(model: str):
    device_type = DEVICE_TYPES[f"ELTAKO/{model}"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == EEP("F6-02-01")


@pytest.mark.parametrize(
    ("data", "button"),
    [
        # the four codes a radio module sends, as in the Eltako manuals of the
        # pushbuttons and of the FMH8 (two modules, the same four codes each)
        pytest.param(0x70, "b0", id="0x70"),
        pytest.param(0x50, "b1", id="0x50"),
        pytest.param(0x30, "a0", id="0x30"),
        pytest.param(0x10, "a1", id="0x10"),
    ],
)
def test_button_press_is_decoded(data: int, button: str):
    handler = EEPHandler(EEP_SPECIFICATIONS[EEP("F6-02-01")])

    message = handler.decode(
        ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, PRESSED)
    )

    assert message.decoded["R1"].value == button
    assert message.decoded["EB"].value == "pressed"
    assert message.decoded["SA"].value == "No 2nd action"


def test_release_is_decoded():
    handler = EEPHandler(EEP_SPECIFICATIONS[EEP("F6-02-01")])

    message = handler.decode(
        ERP1Telegram(RORG.RORG_RPS, bytes([0x00]), SENDER, RELEASED)
    )

    assert message.decoded["EB"].value == "released"


def test_two_buttons_pressed_at_once_are_both_decoded():
    # as sent by a pushbutton with two rockers: a1 together with b0
    handler = EEPHandler(EEP_SPECIFICATIONS[EEP("F6-02-01")])

    message = handler.decode(
        ERP1Telegram(RORG.RORG_RPS, bytes([0x17]), SENDER, PRESSED)
    )

    assert message.decoded["R1"].value == "a1"
    assert message.decoded["R2"].value == "b0"
    assert message.decoded["SA"].value == "2nd action valid"


# --- Eltako F6T55EB, captured from a device ------------------------------------------------

# An F6T55EB-wg sends its six buttons from two IDs in the base ID range: two rockers from the
# first, the third rocker from the next. Its learn button sends a teach-in and a presence
# telegram (A5-07-01) from a third ID.
F6T55EB_FIRST = BaseAddress("FF:C5:EE:01")
F6T55EB_SECOND = BaseAddress("FF:C5:EE:02")
F6T55EB_PRESENCE = EURID("05:26:8B:DC")


@pytest.mark.parametrize(
    ("sender", "data", "button"),
    [
        pytest.param(F6T55EB_FIRST, 0x70, "b0", id="first_0x70"),
        pytest.param(F6T55EB_FIRST, 0x50, "b1", id="first_0x50"),
        pytest.param(F6T55EB_FIRST, 0x30, "a0", id="first_0x30"),
        pytest.param(F6T55EB_FIRST, 0x10, "a1", id="first_0x10"),
        pytest.param(F6T55EB_SECOND, 0x70, "b0", id="second_0x70"),
        pytest.param(F6T55EB_SECOND, 0x50, "b1", id="second_0x50"),
    ],
)
def test_captured_buttons_of_an_f6t55eb(sender: BaseAddress, data: int, button: str):
    handler = EEPHandler(EEP_SPECIFICATIONS[DEVICE_TYPES["ELTAKO/F6T55EB"].eep])

    pressed = handler.decode(ERP1Telegram(RORG.RORG_RPS, bytes([data]), sender, 0x30))
    released = handler.decode(ERP1Telegram(RORG.RORG_RPS, bytes([0x00]), sender, 0x20))

    assert pressed.decoded["R1"].value == button
    assert pressed.decoded["EB"].value == "pressed"
    assert released.decoded["EB"].value == "released"


def test_captured_presence_telegram_of_an_f6t55eb():
    handler = EEPHandler(EEP_SPECIFICATIONS[EEP("A5-07-01")])

    message = handler.decode(
        ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("A200FF08"), F6T55EB_PRESENCE, 0x00)
    )

    # Data byte 3 holds the operating voltage (3.24 V), but data byte 0 (0x08) says that
    # the telegram carries none, so only the presence is reported
    assert message.decoded["SVC"].value == pytest.approx(3.24)
    assert {o: v.value for o, v in message.values.items()} == {Observable.MOTION: True}


# --- Eltako FS55E, captured from a device --------------------------------------------------

# An FS55E-wg sends 0x76 when switched to the top and 0x56 to the bottom, status 0x30, from
# its own ID, and never a release telegram (26 switchings).
FS55E = EURID("00:3D:79:07")


def test_fs55e_is_listed_with_f6_02_01():
    device_type = DEVICE_TYPES["ELTAKO/FS55E"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == EEP("F6-02-01")


@pytest.mark.parametrize(
    ("data", "button"), [(0x76, "b0"), (0x56, "b1")], ids=["top", "bottom"]
)
def test_captured_switching_of_an_fs55e(data: int, button: str):
    handler = EEPHandler(EEP_SPECIFICATIONS[DEVICE_TYPES["ELTAKO/FS55E"].eep])

    message = handler.decode(ERP1Telegram(RORG.RORG_RPS, bytes([data]), FS55E, 0x30))

    assert message.decoded["R1"].value == button
    assert message.decoded["EB"].value == "pressed"
    assert message.decoded["SA"].value == "No 2nd action"
