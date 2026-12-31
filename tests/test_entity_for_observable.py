"""Entity.for_observable(): a read-only entity that reports a single observable."""

from enocean_async.semantics.entity import Entity, EntityCategory
from enocean_async.semantics.observable import Observable


def test_its_id_is_the_name_of_the_observable():
    assert Entity.for_observable(Observable.WATER_DETECTED) == Entity(
        id="water_detected", observables=frozenset({Observable.WATER_DETECTED})
    )


def test_another_id_and_category():
    entity = Entity.for_observable(
        Observable.VOLTAGE, id="supply_voltage", category=EntityCategory.DIAGNOSTIC
    )
    assert entity == Entity(
        id="supply_voltage",
        observables=frozenset({Observable.VOLTAGE}),
        category=EntityCategory.DIAGNOSTIC,
    )
