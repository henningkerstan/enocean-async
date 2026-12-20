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


def _fields(spec):
    for telegram in (*spec.telegrams.values(), *spec.other_rorg_telegrams.values()):
        yield from telegram.datafields


def _fields_with_observable_values():
    for eep, spec in EEP_SPECIFICATIONS.items():
        for field in _fields(spec):
            if field.observable_values is not None:
                yield pytest.param(field, id=f"{eep}-{field.id}")


def test_some_fields_have_observable_values():
    assert list(_fields_with_observable_values())


@pytest.mark.parametrize("field", list(_fields_with_observable_values()))
def test_observable_values_are_values_of_a_named_set(field):
    """observable_values maps raw values to an ENUM observable's values, not to a bool."""
    assert field.observable is not None
    assert field.observable.kind == ValueKind.ENUM
    assert field.true_values is None
    assert field.false_values is None
    assert set(field.observable_values.values()) <= set(
        field.observable.possible_values
    )


@pytest.mark.parametrize("field", list(_fields_with_observable_values()))
def test_observable_values_map_raw_values_the_enumeration_lists(field):
    """A raw value range_enum does not list never reaches observable_values."""
    if field.range_enum is not None:
        assert set(field.observable_values) <= set(field.range_enum)


def test_no_named_set_field_reports_a_text_it_does_not_declare():
    """Without observable_values, the text of range_enum is the value: it must be declared."""
    undeclared = sorted(
        f"{spec.eep}: {field.id}: {text}"
        for spec in EEP_SPECIFICATIONS.values()
        for field in _fields(spec)
        if field.observable is not None
        and field.observable.kind == ValueKind.ENUM
        and field.observable_values is None
        for text in (field.range_enum or {None: "no range_enum"}).values()
        if text not in field.observable.possible_values
    )

    assert undeclared == []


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
    observable_of_field = {
        field.id: field.observable for field in _fields(spec) if field.observable
    }
    rng = random.Random(f"{eep}-{cmd}")
    for _ in range(200):
        erp1 = ERP1Telegram(RORG(eep.rorg), rng.randbytes(telegram.byte_size), SENDER)
        if spec.cmd_size:
            total = 8 * telegram.byte_size
            offset = (
                spec.cmd_offset if spec.cmd_offset >= 0 else total + spec.cmd_offset
            )
            erp1.set_bitstring_raw_value(offset, spec.cmd_size, cmd)

        message = EEPHandler(spec).decode(erp1)

        for observable, value in message.values.items():
            assert not str(value.value).startswith("Unknown("), (observable, value)
            if observable.kind == ValueKind.ENUM:
                assert value.value in observable.possible_values, (observable, value)
        for field_id, value in message.field_values.items():
            observable = observable_of_field[field_id]
            assert not str(value.value).startswith("Unknown("), (observable, value)
            if observable.kind == ValueKind.ENUM:
                assert value.value in observable.possible_values, (observable, value)
