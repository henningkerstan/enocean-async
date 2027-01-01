"""Tests for the values of button_event that each button entity declares (Entity.possible_enum_values)."""

import pytest

from enocean_async import EEP, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.semantics.entity import Entity

# in the order of Observable.BUTTON_EVENT.possible_values
PRESS_RELEASE = ["press_start", "single_press", "long_press_start", "long_press_end"]
GESTURES = ["single_press", "multi_press", "long_press_start", "long_press_end"]


def _button_entities():
    for eep, spec in EEP_SPECIFICATIONS.items():
        for entity in spec.entities:
            if Observable.BUTTON_EVENT in entity.observables:
                yield pytest.param(entity, id=f"{eep}-{entity.id}")


@pytest.mark.parametrize("entity", list(_button_entities()))
def test_every_button_declares_its_events(entity: Entity):
    # an integration offers only these as the entity's event types
    assert entity.possible_enum_values.get(Observable.BUTTON_EVENT)


@pytest.mark.parametrize(
    ("eep", "entity_id", "events"),
    [
        ("F6-01-01", "button", PRESS_RELEASE),
        ("F6-02-01", "a0", PRESS_RELEASE),
        ("F6-03-01", "d1", PRESS_RELEASE),
        ("D2-03-0A", "button", GESTURES),
        ("A5-08-01", "occupancy_button", ["press_start"]),
        ("A5-10-1F", "unoccupancy_button", ["press_start"]),
    ],
)
def test_events_of_each_kind_of_button(eep: str, entity_id: str, events: list):
    entities = {e.id: e for e in EEP_SPECIFICATIONS[EEP(eep)].entities}

    assert entities[entity_id].possible_values(Observable.BUTTON_EVENT) == events


def test_possible_enum_values_must_be_values_of_the_observable():
    with pytest.raises(ValueError, match="no values of"):
        Entity(
            id="button",
            observables=frozenset({Observable.BUTTON_EVENT}),
            possible_enum_values={
                Observable.BUTTON_EVENT: frozenset({"press_start", "tapped"})
            },
        )


def test_possible_enum_values_need_an_observable_of_kind_enum():
    with pytest.raises(ValueError, match="no observable of kind ENUM"):
        Entity(
            id="temperature",
            observables=frozenset({Observable.TEMPERATURE}),
            possible_enum_values={Observable.TEMPERATURE: frozenset()},
        )


def test_possible_enum_values_need_an_observable_of_the_entity():
    with pytest.raises(ValueError, match="no observable of kind ENUM"):
        Entity(
            id="button",
            observables=frozenset({Observable.BUTTON_EVENT}),
            possible_enum_values={Observable.WINDOW_STATE: frozenset({"open"})},
        )


def test_possible_enum_values_are_read_only():
    values = {Observable.BUTTON_EVENT: frozenset({"press_start"})}
    entity = Entity(
        id="button",
        observables=frozenset({Observable.BUTTON_EVENT}),
        possible_enum_values=values,
    )
    values[Observable.BUTTON_EVENT] = frozenset({"long_press_start"})

    assert entity.possible_enum_values[Observable.BUTTON_EVENT] == {"press_start"}
    with pytest.raises(TypeError):
        entity.possible_enum_values[Observable.BUTTON_EVENT] = frozenset()  # type: ignore[index]


def test_without_possible_enum_values_all_values_count():
    entity = Entity(id="button", observables=frozenset({Observable.BUTTON_EVENT}))

    assert Observable.BUTTON_EVENT not in entity.possible_enum_values
    assert (
        entity.possible_values(Observable.BUTTON_EVENT)
        == Observable.BUTTON_EVENT.possible_values
    )


def test_possible_values_keep_the_order_of_the_observable():
    entity = Entity(
        id="button",
        observables=frozenset({Observable.BUTTON_EVENT}),
        possible_enum_values={
            Observable.BUTTON_EVENT: frozenset({"long_press_end", "press_start"})
        },
    )

    assert entity.possible_values(Observable.BUTTON_EVENT) == [
        "press_start",
        "long_press_end",
    ]


def test_each_enum_observable_has_its_own_possible_values():
    entity = Entity(
        id="handle",
        observables=frozenset({Observable.BUTTON_EVENT, Observable.WINDOW_STATE}),
        possible_enum_values={Observable.BUTTON_EVENT: frozenset({"press_start"})},
    )

    assert entity.possible_values(Observable.BUTTON_EVENT) == ["press_start"]
    assert (
        entity.possible_values(Observable.WINDOW_STATE)
        == Observable.WINDOW_STATE.possible_values
    )


@pytest.mark.parametrize(
    "observable",
    [
        pytest.param(Observable.WINDOW_STATE, id="not_of_the_entity"),
        pytest.param(Observable.TEMPERATURE, id="not_an_enum"),
    ],
)
def test_possible_values_need_an_enum_observable_of_the_entity(observable):
    entity = Entity(
        id="button",
        observables=frozenset({Observable.BUTTON_EVENT, Observable.TEMPERATURE}),
    )

    with pytest.raises(ValueError, match="has no observable"):
        entity.possible_values(observable)
