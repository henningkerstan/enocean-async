"""F6-02: Rocker Switch, 2 Rocker - Application Styles 1 & 2.

This module contains F6-02-01 and F6-02-02 profiles, which share identical
telegram structures and only differ in their application-level interpretation.

Profiles in this module:
- F6-02-01: Light and blind control - application style 1
- F6-02-02: Light and blind control - application style 2
"""

from ...semantics.entity import EntityCategory, NumberRange
from ...semantics.observable import Observable
from ...semantics.observers.button import (
    DEFAULT_HOLD_THRESHOLD,
    DEFAULT_RELEASE_TIMEOUT,
    HOLD_THRESHOLD,
    RELEASE_TIMEOUT,
    f6_button_factory,
)
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

# Shared datafields definition for all F6-02-xx profiles
_F6_02_DATAFIELDS = [
    EEPDataField(
        id="R1",
        name="Rocker 1st action",
        offset=0,
        size=3,
        range_enum={
            0: "a1",
            1: "a0",
            2: "b1",
            3: "b0",
        },
    ),
    EEPDataField(
        id="EB",
        name="Energy bow",
        offset=3,
        size=1,
        range_enum={0: "released", 1: "pressed"},
    ),
    EEPDataField(
        id="R2",
        name="Rocker 2nd action",
        offset=4,
        size=3,
        range_enum={
            0: "a1",
            1: "a0",
            2: "b1",
            3: "b0",
        },
    ),
    EEPDataField(
        id="SA",
        name="2nd action",
        offset=7,
        size=1,
        range_enum={0: "No 2nd action", 1: "2nd action valid"},
    ),
]

_F6_02_FACTORIES = [f6_button_factory()]

_F6_02_ENTITIES = [
    Entity(id="a0", observables=frozenset({Observable.BUTTON_EVENT})),
    Entity(id="a1", observables=frozenset({Observable.BUTTON_EVENT})),
    Entity(id="b0", observables=frozenset({Observable.BUTTON_EVENT})),
    Entity(id="b1", observables=frozenset({Observable.BUTTON_EVENT})),
    Entity(
        id=HOLD_THRESHOLD,
        config_spec=NumberRange(
            min_value=0.1,
            max_value=2.0,
            step=0.1,
            unit="s",
            default=DEFAULT_HOLD_THRESHOLD,
        ),
        category=EntityCategory.CONFIG,
    ),
    Entity(
        id=RELEASE_TIMEOUT,
        config_spec=NumberRange(
            min_value=5.0,
            max_value=300.0,
            step=1.0,
            unit="s",
            default=DEFAULT_RELEASE_TIMEOUT,
        ),
        category=EntityCategory.CONFIG,
    ),
]

# Define all F6-02-xx variants using the shared datafields structure
EEP_F6_02_01 = SimpleProfileSpecification(
    eep=EEP("F6-02-01"),
    name="Light and blind control - application style 1",
    datafields=_F6_02_DATAFIELDS,
    observers=_F6_02_FACTORIES,
    entities=_F6_02_ENTITIES,
)

EEP_F6_02_02 = SimpleProfileSpecification(
    eep=EEP("F6-02-02"),
    name="Light and blind control - application style 2",
    datafields=_F6_02_DATAFIELDS,
    observers=_F6_02_FACTORIES,
    entities=_F6_02_ENTITIES,
)
