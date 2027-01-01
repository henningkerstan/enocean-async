"""Tests for the parameters of pass_through_factory(); what the observer reports is tested with the
profiles that use it."""

import asyncio

import pytest

from enocean_async import EURID, Observable, Observation
from enocean_async.eep.message import EEPMessage, ValueWithContext
from enocean_async.semantics.observers.pass_through import (
    EntityByField,
    pass_through_factory,
)

METER = EURID("01:02:03:04")
BY_TARIFF = EntityByField("TI", {0: "energy", 1: "tariff2_energy"})


@pytest.mark.parametrize(
    ("entity", "raw", "expected"),
    [
        pytest.param(None, {}, ["energy"], id="named_after_the_observable"),
        pytest.param("total", {}, ["total"], id="fixed"),
        pytest.param(BY_TARIFF, {"TI": 1}, ["tariff2_energy"], id="by_field"),
        pytest.param(BY_TARIFF, {"TI": 2}, [], id="by_field_value_not_listed"),
        pytest.param(BY_TARIFF, {}, [], id="by_field_message_without_the_field"),
    ],
)
async def test_entity_of_the_observation(
    entity: str | EntityByField | None, raw: dict[str, int], expected: list[str]
):
    observations: list[Observation] = []
    observer = pass_through_factory(Observable.ENERGY, entity=entity)(
        METER, observations.append
    )

    observer.observe(
        EEPMessage(
            sender=METER, raw=raw, values={Observable.ENERGY: ValueWithContext(1.0)}
        )
    )
    await asyncio.sleep(0)  # observers emit on the event loop

    assert [o.entity for o in observations] == expected


def test_entity_by_field_without_entities_is_refused():
    with pytest.raises(ValueError, match="No entity is given for the values of 'TI'"):
        EntityByField("TI", {})


def test_value_field_with_several_observables_is_refused():
    with pytest.raises(ValueError, match="takes no more_observables"):
        pass_through_factory(
            Observable.OUTPUT_VALUE, Observable.SWITCH_STATE, value_field="EDIM"
        )
