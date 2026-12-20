"""Tests for observables of enumerated fields: a value the enumeration does not list gives no value."""

import random

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.value_kind import ValueKind

SENDER = EURID("01:02:03:04")


def decode(eep: EEP, rorg: RORG, data: bytes) -> dict:
    telegram = ERP1Telegram(rorg, data, SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


@pytest.mark.parametrize(
    ("data", "state"), [(0xD0, "tilted"), (0xE0, "open"), (0xF0, "closed")]
)
def test_window_handle_eltako(data: int, state: str):
    values = decode(EEP("F6-10-00.ELTAKO"), RORG.RORG_RPS, bytes([data]))

    assert values[Observable.WINDOW_STATE] == state


@pytest.mark.parametrize("data", [0x00, 0xC0, 0xF1])
def test_window_handle_eltako_with_an_unlisted_value_gives_no_window_state(data: int):
    values = decode(EEP("F6-10-00.ELTAKO"), RORG.RORG_RPS, bytes([data]))

    assert Observable.WINDOW_STATE not in values


def pilot_wire_mode_response(mode: int) -> bytes:
    """D2-01 CMD 0xA (actuator pilot wire mode response): CMD in DB1.3...0, PM in DB0.2...0."""
    return bytes([0x0A, mode])


@pytest.mark.parametrize(
    ("mode", "value"),
    [
        (0, "off"),
        (1, "comfort"),
        (2, "eco"),
        (3, "anti_freeze"),
        (4, "comfort_1"),
        (5, "comfort_2"),
    ],
)
def test_pilot_wire_mode(mode: int, value: str):
    values = decode(EEP("D2-01-00"), RORG.RORG_VLD, pilot_wire_mode_response(mode))

    assert values[Observable.PILOT_WIRE_MODE] == value


def test_pilot_wire_mode_keeps_the_text_of_the_profile():
    telegram = ERP1Telegram(RORG.RORG_VLD, pilot_wire_mode_response(3), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP("D2-01-00")]).decode(telegram)

    assert message.decoded["PM"].value == "Anti-freeze"


@pytest.mark.parametrize("mode", [6, 7])
def test_reserved_pilot_wire_mode_gives_no_value(mode: int):
    values = decode(EEP("D2-01-00"), RORG.RORG_VLD, pilot_wire_mode_response(mode))

    assert Observable.PILOT_WIRE_MODE not in values


def _telegrams():
    for eep, spec in EEP_SPECIFICATIONS.items():
        for cmd, telegram in spec.telegrams.items():
            if spec.cmd_size and cmd >= 1 << spec.cmd_size:
                continue  # selected by an extended command ID, which decoding does not evaluate yet
            yield pytest.param(eep, cmd, telegram, id=f"{eep}-{cmd}")


@pytest.mark.parametrize(("eep", "cmd", "telegram"), list(_telegrams()))
def test_observable_values_of_random_telegrams(eep, cmd, telegram):
    """Random data for every telegram of every profile never gives an 'Unknown(n)' text, nor a value a named set does not declare."""
    spec = EEP_SPECIFICATIONS[eep]
    rng = random.Random(f"{eep}-{cmd}")
    for _ in range(200):
        erp1 = ERP1Telegram(RORG(eep.rorg), rng.randbytes(telegram.byte_size), SENDER)
        if spec.cmd_size:
            total = 8 * telegram.byte_size
            offset = (
                spec.cmd_offset if spec.cmd_offset >= 0 else total + spec.cmd_offset
            )
            erp1.set_bitstring_raw_value(offset, spec.cmd_size, cmd)

        values = EEPHandler(spec).decode(erp1).values

        for observable, value in values.items():
            assert not str(value.value).startswith("Unknown("), (observable, value)
            if observable.kind == ValueKind.ENUM:
                assert value.value in observable.possible_values, (observable, value)
