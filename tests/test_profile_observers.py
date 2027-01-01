"""The observers of the profiles, and whether every entity of a profile can get its values."""

from collections import Counter
from dataclasses import replace

import pytest

from enocean_async import EEP, EURID, Entity, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.profile import EEPSpecification
from enocean_async.semantics.observers.button import ButtonObserver
from enocean_async.semantics.observers.cover import CoverObserver
from enocean_async.semantics.observers.observer import Observer
from enocean_async.semantics.observers.pass_through import (
    EntityByField,
    PassThroughObserver,
    pass_through_factory,
)

DEVICE = EURID("01:02:03:04")


def observers_of(spec: EEPSpecification) -> list[Observer]:
    return spec.create_observers(DEVICE, None)


def pass_through_observers(spec: EEPSpecification) -> dict[str, set[Observable]]:
    """The observables by entity, for a profile with pass-through observers only."""
    return {
        o.entity: {o.observable, *o.more_observables}
        for o in observers_of(spec)
        if isinstance(o, PassThroughObserver) and isinstance(o.entity, str)
    }


def problems(spec: EEPSpecification) -> list[str]:
    """What keeps entities of the profile from getting their values."""
    entities = {e.id: e for e in (*spec.entities, *spec.optional_entities)}
    telegrams = [*spec.telegrams.values(), *spec.other_rorg_telegrams.values()]
    fields = {f.id: f for t in telegrams for f in t.datafields}
    # EEPMessage.values has an observable if it is computed or just one field of the telegram gives it
    fields_per_telegram = [
        Counter(f.observable for f in t.datafields if f.observable) for t in telegrams
    ]
    given = set(spec.computed_observables) | {
        o for counter in fields_per_telegram for o in counter
    }
    ambiguous = {
        o for counter in fields_per_telegram for o, n in counter.items() if n > 1
    }

    found: list[str] = []
    reported: dict[str, set[Observable]] = {}
    fixed: Counter[Observable] = (
        Counter()
    )  # reported on one entity, whatever the telegram
    for observer in observers_of(spec):
        match observer:
            case PassThroughObserver():
                observables = {observer.observable, *observer.more_observables}
                if observer.value_field is not None:
                    if fields[observer.value_field].observable != observer.observable:
                        found.append(f"field {observer.value_field}: other observable")
                else:
                    found += [f"nothing gives {o.value}" for o in observables - given]
                    found += [
                        f"several fields give {o.value}"
                        for o in observables & ambiguous
                    ]
                if isinstance(observer.entity, EntityByField):
                    # the table may have entities, e.g. channels, that this type does not have
                    ids = set(observer.entity.entity_by_raw.values()) & set(entities)
                else:
                    ids = {observer.entity or observer.observable.value}
                    if observer.value_field is None:
                        fixed.update(observables)
            case CoverObserver():
                observables = {
                    Observable.POSITION,
                    Observable.ANGLE,
                    Observable.COVER_STATE,
                }
                ids = {observer._entity}
            case ButtonObserver():
                observables = {Observable.BUTTON_EVENT}
                ids = {e.id for e in entities.values() if e.observables == observables}
            case _:
                raise NotImplementedError(f"Unknown observer {observer}")
        if not ids:
            found.append(f"an observer of {observables} reports no entity")
        for id_ in ids:
            reported.setdefault(id_, set()).update(observables)

    found += [f"several entities get {o.value}" for o, n in fixed.items() if n > 1]
    found += [f"{id_} is not declared" for id_ in reported if id_ not in entities]
    for entity in entities.values():
        if missing := entity.observables - reported.get(entity.id, set()):
            found.append(f"{entity.id} never gets {sorted(o.value for o in missing)}")
    return found


@pytest.mark.parametrize("eep", EEP_SPECIFICATIONS, ids=str)
def test_every_entity_can_get_its_values(eep: EEP):
    assert problems(EEP_SPECIFICATIONS[eep]) == []


@pytest.mark.parametrize(
    ("eep", "problem"),
    [
        pytest.param("D2-05-00", "nothing gives cover_state", id="cover"),
        pytest.param("F6-02-01", "nothing gives button_event", id="rocker"),
        pytest.param("A5-13-01", "several fields give illumination", id="value_field"),
        pytest.param("A5-12-01", "several entities get energy", id="tariffs"),
        pytest.param("D2-01-12", "several entities get switch_state", id="channels"),
    ],
)
def test_forgotten_special_observer_is_noticed(eep: str, problem: str):
    """The test above fails if a profile does not list the observers that it needs."""
    spec = EEP_SPECIFICATIONS[EEP(eep)]
    assert spec.observer_factories

    assert problem in problems(replace_factories(spec, []))


def test_observer_of_an_undeclared_entity_is_noticed():
    spec = EEP_SPECIFICATIONS[EEP("A5-07-03")]
    factories = [
        pass_through_factory(Observable.VOLTAGE, entity="supply_voltagee"),
        pass_through_factory(Observable.ILLUMINATION),
        pass_through_factory(Observable.MOTION),
    ]

    assert problems(replace_factories(spec, factories)) == [
        "supply_voltagee is not declared",
        "supply_voltage never gets ['voltage']",
    ]


def replace_factories(spec: EEPSpecification, factories: list) -> EEPSpecification:
    """The profile with other observers."""
    return EEPSpecification(
        eep=spec.eep,
        name=spec.name,
        telegrams=spec.telegrams,
        other_rorg_telegrams=spec.other_rorg_telegrams,
        computed_observables=spec.computed_observables,
        entities=spec.entities,
        optional_entities=spec.optional_entities,
        observer_factories=factories,
    )


# --- create_observers() --------------------------------------------------------------------


TEMPERATURE = Entity("temperature", frozenset({Observable.TEMPERATURE}))
LIGHT = Entity("light", frozenset({Observable.OUTPUT_VALUE, Observable.SWITCH_STATE}))
FURTHER = Entity("ch2_counter", frozenset({Observable.COUNTER}))


def test_each_entity_with_observables_gets_a_pass_through_observer():
    spec = EEPSpecification(
        eep=EEP("A5-02-05"),
        name="test",
        entities=[TEMPERATURE, LIGHT, Entity("learn_telegram")],
        optional_entities=[FURTHER],
    )

    assert pass_through_observers(spec) == {
        "temperature": {Observable.TEMPERATURE},
        "light": {Observable.OUTPUT_VALUE, Observable.SWITCH_STATE},
        "ch2_counter": {Observable.COUNTER},
    }


def test_listed_observers_are_all_of_them():
    spec = EEPSpecification(
        eep=EEP("A5-02-05"),
        name="test",
        entities=[TEMPERATURE, LIGHT],
        observer_factories=[pass_through_factory(Observable.TEMPERATURE, entity="temperature")],
    )

    assert pass_through_observers(spec) == {"temperature": {Observable.TEMPERATURE}}


def test_copy_with_other_entities_gets_their_observers():
    spec = EEPSpecification(
        eep=EEP("A5-02-05"), name="test", entities=[TEMPERATURE, LIGHT]
    )

    assert set(pass_through_observers(replace(spec, entities=[LIGHT]))) == {"light"}
