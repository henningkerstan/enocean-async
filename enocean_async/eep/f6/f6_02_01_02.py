"""F6-02: Rocker Switch, 2 Rocker - Application Styles 1 & 2.

This module contains F6-02-01 and F6-02-02 profiles, which share identical
telegram structures and only differ in their application-level interpretation.

Profiles in this module:
- F6-02-01: Light and blind control – application style 1
- F6-02-02: Light and blind control – application style 2
- F6-02-01.ELTAKO.FABH130: Motion sensor (Eltako FABH130), which sends rocker codes for motion
"""

from ...semantics.observable import Observable
from ...semantics.observers.button import BUTTON_CONFIG_ENTITIES, f6_button_factory
from ...semantics.observers.scalar import scalar_factory
from ..id import EEP
from ..profile import (
    EEPDataField,
    EEPSpecification,
    EEPTelegram,
    Entity,
    SimpleProfileSpecification,
)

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
    *BUTTON_CONFIG_ENTITIES,
]

# Define all F6-02-xx variants using the shared datafields structure
EEP_F6_02_01 = SimpleProfileSpecification(
    eep=EEP("F6-02-01"),
    name="Light and blind control – application style 1",
    datafields=_F6_02_DATAFIELDS,
    observers=_F6_02_FACTORIES,
    entities=_F6_02_ENTITIES,
)

EEP_F6_02_02 = SimpleProfileSpecification(
    eep=EEP("F6-02-02"),
    name="Light and blind control – application style 2",
    datafields=_F6_02_DATAFIELDS,
    observers=_F6_02_FACTORIES,
    entities=_F6_02_ENTITIES,
)

# ---------------------------------------------------------------------------
# Eltako FABH130: an outdoor motion sensor that sends rocker codes, 0x70 on motion and 0x00 on
# no motion (Eltako's telegram list "Inhalte der Eltako-Funktelegramme"; Eltako manual
# FABH130/230V, 30 000 466 - 1: "Tastertelegramme" on motion and no motion, with the brightness
# threshold and the follow-up time set on the device). Its output also switches on at power-up,
# and a telegram is sent then (manual). F6-02-01 would report them as button b0 pressed and
# released; this variant reports them as motion.
# ---------------------------------------------------------------------------

_MOTION = 0x70
_NO_MOTION = 0x00

_MOTION_FIELD = EEPDataField(
    id="MOT",
    name="Motion",
    offset=0,
    size=8,
    range_enum={_MOTION: "Motion", _NO_MOTION: "No motion"},
    observable=Observable.MOTION,
    true_values=frozenset({_MOTION}),
)

# The data byte selects the telegram, so that any other rocker code is ignored.
EEP_F6_02_01_ELTAKO_FABH130 = EEPSpecification(
    eep=EEP("F6-02-01.ELTAKO.FABH130"),
    name="Motion sensor (Eltako FABH130)",
    cmd_offset=0,
    cmd_size=8,
    telegrams={
        _MOTION: EEPTelegram("Motion", [_MOTION_FIELD]),
        _NO_MOTION: EEPTelegram("No motion", [_MOTION_FIELD]),
    },
    observers=[scalar_factory(Observable.MOTION)],
    entities=[Entity(id="motion", observables=frozenset({Observable.MOTION}))],
)
