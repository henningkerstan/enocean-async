"""Tests for A5-14-09 (window/door sensor with states open/closed/tilt, supply voltage)."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def decode(data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP("A5-14-09")]).decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


@pytest.mark.parametrize(
    ("data", "state", "voltage"),
    [
        # DB0 as in the Eltako manual of the FFG7B: 0x08, 0x0A, 0x0E
        pytest.param("96000008", "closed", 3.0, id="closed"),
        pytest.param("0000000A", "tilted", 0.0, id="tilted"),
        pytest.param("FA00000E", "open", 5.0, id="open"),
    ],
)
def test_window_state_and_supply_voltage(data: str, state: str, voltage: float):
    values = decode(data)

    assert values[Observable.WINDOW_STATE] == state
    assert values[Observable.VOLTAGE] == pytest.approx(voltage)


def test_reserved_contact_value_gives_no_window_state():
    values = decode("9600000C")

    assert Observable.WINDOW_STATE not in values
    assert values[Observable.VOLTAGE] == pytest.approx(3.0)


@pytest.mark.parametrize("svc", ["FB", "FF"])
def test_supply_voltage_outside_the_valid_range_gives_no_voltage(svc: str):
    values = decode(f"{svc}000008")

    assert Observable.VOLTAGE not in values
    assert values[Observable.WINDOW_STATE] == "closed"


def test_teach_in_telegram_gives_no_window_state():
    # the learn telegram of the Eltako FFG7B
    values = decode("50480D80")

    assert Observable.WINDOW_STATE not in values


def test_entities():
    spec = EEP_SPECIFICATIONS[EEP("A5-14-09")]

    assert [entity.id for entity in spec.entities] == ["supply_voltage", "window_state"]


def test_eltako_ffg7b_is_listed():
    device_type = DEVICE_TYPES["ELTAKO/FFG7B"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == EEP("A5-14-09")


# --- Eltako FFG7B, captured from a device on 2026-12-08 -------------------------------------

# A device of production week 14/25 or later: A5-14-09 as delivered, F6-10-00 after its menu.
# With the square rotor's arrow on R (L not captured), the rotor seen with the housing as
# mounted: up closed, sideways open, down tilted. Each change was sent at once, and the state
# again 3 s after a teach-in; in F6-10-00 the magnet's learn telegram is F0 in any position.


@pytest.mark.parametrize(
    ("data", "state"),
    [
        pytest.param("A2000008", "closed", id="closed"),
        pytest.param("A200000E", "open", id="open"),
        pytest.param("A200000A", "tilted", id="tilted"),
    ],
)
def test_captured_window_states_of_an_ffg7b(data: str, state: str):
    eep = DEVICE_TYPES["ELTAKO/FFG7B"].eep
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram)
    values = {observable: value.value for observable, value in message.values.items()}

    assert values == {
        Observable.WINDOW_STATE: state,
        Observable.VOLTAGE: pytest.approx(3.24),
    }


def test_captured_teach_in_of_an_ffg7b_names_a5_14_09_of_eltako():
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("50480D80"), SENDER)

    assert FourBSTeachInTelegram.from_erp1(telegram).eep == EEP(
        "A5-14-09", Manufacturer.ELTAKO
    )


@pytest.mark.parametrize(
    ("data", "state"),
    [
        pytest.param(0xF0, "closed", id="closed"),
        pytest.param(0xE0, "open", id="open"),
        pytest.param(0xD0, "tilted", id="tilted"),
    ],
)
def test_captured_window_handle_telegrams_of_an_ffg7b(data: int, state: str):
    # F6-10-00 after the menu; the device sent status 0x20 on every telegram
    eep = DEVICE_TYPES["ELTAKO/FFG7B/F6-10-00"].eep
    telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, 0x20)
    message = EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram)

    assert {o: v.value for o, v in message.values.items()} == {
        Observable.WINDOW_STATE: state
    }
