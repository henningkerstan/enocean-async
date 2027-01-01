"""F6-01: Switch Buttons, F6-01-01: Push Button."""

from ...semantics.observable import Observable
from ...semantics.observers.button import (
    BUTTON_CONFIG_ENTITIES,
    PRESS_RELEASE_EVENTS,
    PUSH_BUTTON,
    push_button_factory,
)
from ..id import EEP
from ..profile import EEPDataField, EEPSpecification, EEPTelegram, Entity

_RELEASED = 0x00
_PRESSED = 0x10


def _telegram(name: str) -> EEPTelegram:
    return EEPTelegram(
        name,
        [
            EEPDataField(
                id="PB",
                name="Push button",
                offset=3,
                size=1,
                range_enum={0: "released", 1: "pressed"},
            )
        ],
    )


# The EEP specification sets every other bit of the data byte to 0. The data byte selects the
# telegram, so that a data byte with another bit set, such as a rocker's, is ignored.
EEP_F6_01_01 = EEPSpecification(
    eep=EEP("F6-01-01"),
    name="Push button",
    cmd_offset=0,
    cmd_size=8,
    telegrams={
        _RELEASED: _telegram("Released"),
        _PRESSED: _telegram("Pressed"),
    },
    observer_factories=[push_button_factory()],
    entities=[
        Entity(
            id=PUSH_BUTTON,
            observables=frozenset({Observable.BUTTON_EVENT}),
            possible_enum_values=PRESS_RELEASE_EVENTS,
        ),
        *BUTTON_CONFIG_ENTITIES,
    ],
)
