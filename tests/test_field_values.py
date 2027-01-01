"""Tests for field values: several fields of the same observable in one telegram."""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.message import ValueWithContext
from enocean_async.eep.profile import EEPDataField, SimpleProfileSpecification
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.observers.pass_through import pass_through_factory

SENDER = EURID("01:02:03:04")


def decode(spec: SimpleProfileSpecification, data: str):
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    return EEPHandler(spec).decode(telegram)


def profile(*datafields: EEPDataField) -> SimpleProfileSpecification:
    """A profile made up for the test; its EEP is only a label."""
    return SimpleProfileSpecification(
        eep=EEP("A5-02-05"), name="test", datafields=list(datafields)
    )


def temperature(id: str, offset: int) -> EEPDataField:
    return EEPDataField(
        id=id,
        name=id,
        offset=offset,
        size=8,
        range_min=0,
        range_max=250,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 250.0,
        observable=Observable.TEMPERATURE,
    )


TWO_TEMPERATURES = profile(temperature("T1", 0), temperature("T2", 8))


def test_every_field_of_one_observable_keeps_its_value():
    message = decode(TWO_TEMPERATURES, "0A140000")

    assert message.field_values["T1"].value == pytest.approx(10.0)
    assert message.field_values["T2"].value == pytest.approx(20.0)


def test_an_observable_of_several_fields_has_no_single_value():
    message = decode(TWO_TEMPERATURES, "0A140000")

    assert Observable.TEMPERATURE not in message.values


def test_an_observable_of_one_field_has_its_value_in_both():
    message = decode(profile(temperature("T1", 0)), "0A000000")

    assert message.values[Observable.TEMPERATURE].value == pytest.approx(10.0)
    assert message.field_values == {"T1": message.values[Observable.TEMPERATURE]}


def test_a_value_outside_the_valid_range_is_left_out():
    message = decode(TWO_TEMPERATURES, "FF140000")

    assert "T1" not in message.field_values
    assert message.field_values["T2"].value == pytest.approx(20.0)


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        pytest.param(1, True, id="true_value"),
        pytest.param(0, False, id="false_value"),
        pytest.param(2, None, id="neither"),
    ],
)
def test_a_two_state_value_is_a_bool(raw: int, value: bool | None):
    motion = EEPDataField(
        id="M",
        name="Motion",
        offset=0,
        size=2,
        range_enum={0: "No", 1: "Yes", 2: "Unknown"},
        observable=Observable.MOTION,
        true_values=frozenset({1}),
        false_values=frozenset({0}),
    )

    message = decode(profile(motion), f"{raw << 6:02X}000000")

    if value is None:
        assert "M" not in message.field_values
    else:
        assert message.field_values["M"].value is value


def test_a_field_without_observable_has_no_field_value():
    plain = EEPDataField(id="P", name="Plain", offset=0, size=8)

    assert decode(profile(plain), "0A000000").field_values == {}


def test_a5_13_01_keeps_the_sun_intensity_of_each_direction():
    message = decode(EEP_SPECIFICATIONS[EEP("A5-13-01")], "44221128")

    assert {f: v.value for f, v in message.field_values.items()} == {
        "SNW": pytest.approx(40000.0),
        "SNS": pytest.approx(20000.0),
        "SNE": pytest.approx(10000.0),
    }
    assert Observable.ILLUMINATION not in message.values


@pytest.mark.parametrize(
    ("field_id", "value"),
    [
        pytest.param("T1", 10.0, id="first_field"),
        pytest.param("T2", 20.0, id="second_field"),
        pytest.param("T3", None, id="unknown_field"),
    ],
)
async def test_pass_through_observer_reads_its_field(
    field_id: str, value: float | None
):
    observations: list[Observation] = []

    pass_through_factory(Observable.TEMPERATURE, entity="t", value_field=field_id)(
        SENDER, observations.append
    ).observe(decode(TWO_TEMPERATURES, "0A140000"))
    await asyncio.sleep(0)  # observers emit on the event loop

    if value is None:
        assert observations == []
    else:
        assert [o.entity for o in observations] == ["t"]
        assert observations[0].values[Observable.TEMPERATURE] == pytest.approx(value)


def test_a_field_of_the_telegram_takes_precedence_over_a_computed_observable():
    """values and field_values agree: an observable that a field carries is not computed."""
    spec = SimpleProfileSpecification(
        eep=EEP("A5-02-05"),
        name="test",
        datafields=[temperature("T1", 0)],
        computed_observables={
            Observable.TEMPERATURE: lambda _raw, _decoded, _config: ValueWithContext(
                name="resolved", value=99.0, unit="°C"
            ),
            Observable.HUMIDITY: lambda _raw, _decoded, _config: ValueWithContext(
                name="resolved", value=50.0, unit="%"
            ),
        },
    )

    message = decode(spec, "0A000000")

    assert message.values[Observable.TEMPERATURE].value == pytest.approx(10.0)
    assert message.field_values == {"T1": message.values[Observable.TEMPERATURE]}
    assert message.values[Observable.HUMIDITY].value == pytest.approx(50.0)
