"""F6-03: Rocker switch, 4 rocker – application styles 1 and 2.

The two profiles share the telegrams and differ in what the buttons mean only: in style 1 the
button I (0) switches the light on, dims down and moves a blind closed, in style 2 it switches
the light on, dims up and moves a blind open. Each of the four rockers A...D has the buttons
I and 0 (entities ``a1``, ``a0``, ... ``d0``).

A telegram is an N-message (NU = 1 in the status) with the first and an optional second button,
or a U-message (NU = 0) with the number of buttons pressed at the same time. A U-message tells
no buttons: its press is ignored, and its release, like that of an N-message, releases the
buttons that are pressed.
"""

from ...semantics.observable import Observable
from ...semantics.observers.button import (
    BUTTON_CONFIG_ENTITIES,
    PRESS_RELEASE_EVENTS,
    rocker_factory,
)
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification
from .f6_02_01_02 import MESSAGE_TYPE

_BUTTONS = {0: "a1", 1: "a0", 2: "b1", 3: "b0", 4: "c1", 5: "c0", 6: "d1", 7: "d0"}

_DATAFIELDS = [
    EEPDataField(
        id="R1", name="Rocker 1st action", offset=0, size=3, range_enum=_BUTTONS
    ),
    EEPDataField(
        id="EB",
        name="Energy bow",
        offset=3,
        size=1,
        range_enum={0: "released", 1: "pressed"},
    ),
    EEPDataField(
        id="R2", name="Rocker 2nd action", offset=4, size=3, range_enum=_BUTTONS
    ),
    EEPDataField(
        id="SA",
        name="2nd action",
        offset=7,
        size=1,
        range_enum={0: "No 2nd action", 1: "2nd action valid"},
    ),
    MESSAGE_TYPE,
]

_ENTITIES = [
    *(
        Entity(
            id=button,
            observables=frozenset({Observable.BUTTON_EVENT}),
            possible_enum_values=PRESS_RELEASE_EVENTS,
        )
        for button in sorted(_BUTTONS.values())
    ),
    *BUTTON_CONFIG_ENTITIES,
]

EEP_F6_03_01 = SimpleProfileSpecification(
    eep=EEP("F6-03-01"),
    name="Light and blind control – application style 1",
    datafields=_DATAFIELDS,
    observer_factories=[rocker_factory()],
    entities=_ENTITIES,
)

EEP_F6_03_02 = SimpleProfileSpecification(
    eep=EEP("F6-03-02"),
    name="Light and blind control – application style 2",
    datafields=_DATAFIELDS,
    observer_factories=[rocker_factory()],
    entities=_ENTITIES,
)

__all__ = ["EEP_F6_03_01", "EEP_F6_03_02"]
