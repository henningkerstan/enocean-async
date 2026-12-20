"""F6-02: Rocker Switch, 2 Rocker - Application Styles 1 & 2.

This module contains F6-02-01, F6-02-02 and F6-02-03 profiles, which share identical
telegram structures and only differ in their application-level interpretation.

Profiles in this module:
- F6-02-01: Light and blind control – application style 1
- F6-02-02: Light and blind control – application style 2
- F6-02-03: Light control – application style 1
- F6-02-01.ELTAKO.FABH130: Motion sensor (Eltako FABH130), which sends rocker codes for motion
- F6-02-01.ELTAKO.FSM60B: Water sensor (Eltako FSM60B), which sends rocker codes for water
- F6-02-01.ELTAKO.FSSG: Signal generator (Eltako FSSG-230V), whose confirmations are rocker codes
"""

from ...semantics.observable import Observable
from ...semantics.observers.button import (
    BUTTON_CONFIG_ENTITIES,
    PRESS_RELEASE_EVENTS,
    f6_button_factory,
)
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..profile import (
    EEPDataField,
    EEPSpecification,
    EEPTelegram,
    Entity,
    SimpleProfileSpecification,
)

# NU in the status: an N-message (1) names the buttons in R1 and R2, a U-message (0) gives in R1
# the number of buttons pressed at the same time ("3 or 4 buttons" for F6-02), or no button
# when released. The button observer ignores a pressed U-message.
MESSAGE_TYPE = EEPDataField(
    id="NU",
    name="Message type",
    offset=3,
    size=1,
    in_status=True,
    range_enum={0: "U-message", 1: "N-message"},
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
    MESSAGE_TYPE,
]

_F6_02_FACTORIES = [f6_button_factory()]

_F6_02_ENTITIES = [
    Entity(
        id="a0",
        observables=frozenset({Observable.BUTTON_EVENT}),
        possible_enum_values=PRESS_RELEASE_EVENTS,
    ),
    Entity(
        id="a1",
        observables=frozenset({Observable.BUTTON_EVENT}),
        possible_enum_values=PRESS_RELEASE_EVENTS,
    ),
    Entity(
        id="b0",
        observables=frozenset({Observable.BUTTON_EVENT}),
        possible_enum_values=PRESS_RELEASE_EVENTS,
    ),
    Entity(
        id="b1",
        observables=frozenset({Observable.BUTTON_EVENT}),
        possible_enum_values=PRESS_RELEASE_EVENTS,
    ),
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

EEP_F6_02_03 = SimpleProfileSpecification(
    eep=EEP("F6-02-03"),
    name="Light control – application style 1",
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
    observers=[pass_through_factory(Observable.MOTION)],
    entities=[Entity(id="motion", observables=frozenset({Observable.MOTION}))],
)


# ---------------------------------------------------------------------------
# Eltako FSM60B with the water probe FWS60, jumper on position 1 or 2: rocker codes instead of
# A5-30-03 (Eltako manual FSM60B, 30 000 459 - 1: position 1 "Doppelwippe unten links
# drücken", position 2 "Doppelwippe oben rechts und unten rechts drücken"). Captured from a
# device: position 1 sends 0x10 when the probe gets wet and the release 0x00 for dry, position
# 2 sends 0x70 for wet and 0x50 for dry. Water was sent at once; dry, in most cases, only when
# the module sent again. A press of its LRN button sends the water code too, so it is reported
# as water for a moment: 00, 10, 00 was seen in position 1, 70, 50 in position 2. The codes of
# the two positions differ, so one variant reads both.
# ---------------------------------------------------------------------------

_WATER_POSITION_1 = 0x10
_DRY_POSITION_1 = 0x00
_WATER_POSITION_2 = 0x70
_DRY_POSITION_2 = 0x50

_WATER_CODES = frozenset({_WATER_POSITION_1, _WATER_POSITION_2})

_WATER_FIELD = EEPDataField(
    id="WAT",
    name="Water",
    offset=0,
    size=8,
    range_enum={
        _WATER_POSITION_1: "Water",
        _DRY_POSITION_1: "Dry",
        _WATER_POSITION_2: "Water",
        _DRY_POSITION_2: "Dry",
    },
    observable=Observable.WATER_DETECTED,
    true_values=_WATER_CODES,
)

# The data byte selects the telegram, so that any other rocker code is ignored.
EEP_F6_02_01_ELTAKO_FSM60B = EEPSpecification(
    eep=EEP("F6-02-01.ELTAKO.FSM60B"),
    name="Water sensor (Eltako FSM60B)",
    cmd_offset=0,
    cmd_size=8,
    telegrams={
        code: EEPTelegram("Water" if code in _WATER_CODES else "Dry", [_WATER_FIELD])
        for code in (
            _WATER_POSITION_1,
            _DRY_POSITION_1,
            _WATER_POSITION_2,
            _DRY_POSITION_2,
        )
    },
    observers=[pass_through_factory(Observable.WATER_DETECTED)],
    entities=[
        Entity(
            id=Observable.WATER_DETECTED.value,
            observables=frozenset({Observable.WATER_DETECTED}),
        )
    ],
)


# ---------------------------------------------------------------------------
# Eltako FSSG-230V, a socket signal generator: once its confirmation telegrams are switched on
# (a taught-in rocker tapped 7 times plus once long), it reports its state as rocker codes:
# 0x30 alarm readiness on, 0x10 off, 0x70 relay on, 0x50 relay off (Eltako manual FSSG-230V,
# 30 000 358 - 1). Captured from a device: after each switching of the readiness 0x50 and then
# 0x30 or 0x10, and 0x50 every 0.8 s while it warned of a window left open, with a lamp plugged
# in. Relay on (0x70) is the manual's only: no alarm was captured, so it was not seen.
# ---------------------------------------------------------------------------

_READINESS_ON = 0x30
_READINESS_OFF = 0x10
_RELAY_ON = 0x70
_RELAY_OFF = 0x50

_READINESS_FIELD = EEPDataField(
    id="ARM",
    name="Alarm readiness",
    offset=0,
    size=8,
    range_enum={_READINESS_ON: "On", _READINESS_OFF: "Off"},
    observable=Observable.ALARM_ARMED,
    true_values=frozenset({_READINESS_ON}),
)

_RELAY_FIELD = EEPDataField(
    id="REL",
    name="Relay",
    offset=0,
    size=8,
    range_enum={_RELAY_ON: "On", _RELAY_OFF: "Off"},
    observable=Observable.SWITCH_STATE,
    true_values=frozenset({_RELAY_ON}),
)

# The data byte selects the telegram, so that any other rocker code is ignored.
EEP_F6_02_01_ELTAKO_FSSG = EEPSpecification(
    eep=EEP("F6-02-01.ELTAKO.FSSG"),
    name="Signal generator (Eltako FSSG-230V)",
    cmd_offset=0,
    cmd_size=8,
    telegrams={
        _READINESS_ON: EEPTelegram("Alarm readiness on", [_READINESS_FIELD]),
        _READINESS_OFF: EEPTelegram("Alarm readiness off", [_READINESS_FIELD]),
        _RELAY_ON: EEPTelegram("Relay on", [_RELAY_FIELD]),
        _RELAY_OFF: EEPTelegram("Relay off", [_RELAY_FIELD]),
    },
    observers=[
        pass_through_factory(Observable.ALARM_ARMED),
        pass_through_factory(Observable.SWITCH_STATE, entity_id="relay"),
    ],
    entities=[
        Entity(id="alarm_armed", observables=frozenset({Observable.ALARM_ARMED})),
        Entity(id="relay", observables=frozenset({Observable.SWITCH_STATE})),
    ],
)
