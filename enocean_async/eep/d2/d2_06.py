"""D2-06: Multisensor window handles.

D2-06-01: A window handle with an alarm, and with further sensors and buttons depending on the
product.

Reference: EnOcean Equipment Profiles (EEP), D2-06-01 (submitted by SODA).

The first byte selects the message. The handle sends its sensor values (0x00) at every event and
at an interval, and its configuration (0x10) and log (0x20...0x23) only on request; those are only
decoded. The command with the settings (0x80) goes to the handle and is not supported yet.

A feature the handle does not have is marked as not supported in every message, so its entity is
optional: the device gets it with the first value.

The profile says only of the lowered handle that it is closed. That a raised handle means tilted
and one to the side open is how tilt and turn windows work.

Decoded, but without an observable:
- the tilt sensor of the window: "not tilted" can mean open or closed;
- the vacation mode: this message only tells of a change made at the handle itself.
"""

from ...semantics.observable import Observable
from ...semantics.observers.button import (
    BUTTON_CONFIG_ENTITIES,
    PRESS_RELEASE_EVENTS,
    push_button_factory,
)
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..profile import EEPDataField, EEPSpecification, EEPTelegram, Entity

# values of every 4-bit field, in which a feature has no state to report
_NO_STATE = {0xE: "Invalid", 0xF: "Not supported"}

_ALARMS = {"BAL": "burglary_alarm", "PPAL": "protection_plus_alarm"}
_BUTTONS = {"BL": "button_left", "BR": "button_right"}


def _detector(
    id: str, name: str, offset: int, texts: tuple[str, str], observable: Observable
) -> EEPDataField:
    return EEPDataField(
        id=id,
        name=name,
        offset=offset,
        size=4,
        range_enum={0: texts[0], 1: texts[1], **_NO_STATE},
        observable=observable,
        true_values=frozenset({1}),
        false_values=frozenset({0}),
    )


def _button(id: str, name: str, offset: int) -> EEPDataField:
    # PushButtonObserver reads the texts "pressed" and "released"
    return EEPDataField(
        id=id,
        name=name,
        offset=offset,
        size=4,
        range_enum={0: "no change", 1: "pressed", 2: "released", **_NO_STATE},
    )


def _scaled(
    id: str,
    name: str,
    offset: int,
    size: int,
    range_max: int,
    scale: tuple[float, float],
    unit: str,
    observable: Observable,
) -> EEPDataField:
    # a raw value above range_max is reserved, invalid, not supported or over range: no value
    return EEPDataField(
        id=id,
        name=name,
        offset=offset,
        size=size,
        range_min=0,
        range_max=range_max,
        scale_min_fn=lambda _: scale[0],
        scale_max_fn=lambda _: scale[1],
        unit_fn=lambda _: unit,
        observable=observable,
    )


def _switched(id: str, name: str, offset: int) -> EEPDataField:
    return EEPDataField(
        id=id, name=name, offset=offset, size=1, range_enum={0: "Off", 1: "On"}
    )


def _seconds(id: str, name: str, offset: int, size: int, shortest: int) -> EEPDataField:
    return EEPDataField(
        id=id,
        name=name,
        offset=offset,
        size=size,
        range_min=shortest,
        scale_min_fn=lambda _: float(shortest),
        unit_fn=lambda _: "s",
    )


def _log(number: int, *counts: tuple[str, str]) -> EEPTelegram:
    """A message of the log: 32-bit counts, one after the other behind the message type."""
    return EEPTelegram(
        name=f"Log data {number}",
        datafields=[
            EEPDataField(id=id, name=name, offset=8 + 32 * index, size=32)
            for index, (id, name) in enumerate(counts)
        ],
    )


_SENSOR_VALUES = EEPTelegram(
    name="Sensor values",
    datafields=[
        _detector(
            "BAL",
            "Burglary alarm",
            8,
            ("No alarm", "Alarm"),
            Observable.TAMPER_DETECTED,
        ),
        _detector(
            "PPAL",
            "Protection Plus alarm",
            12,
            ("No alarm", "Alarm"),
            Observable.TAMPER_DETECTED,
        ),
        EEPDataField(
            id="HP",
            name="Handle position",
            offset=16,
            size=4,
            range_enum={
                0: "Undefined",
                1: "Up",
                2: "Down",
                3: "Left",
                4: "Right",
                **_NO_STATE,
            },
            observable=Observable.WINDOW_STATE,
            observable_values={1: "tilted", 2: "closed", 3: "open", 4: "open"},
        ),
        EEPDataField(
            id="WS",
            name="Window state",
            offset=20,
            size=4,
            range_enum={0: "Undefined", 1: "Not tilted", 2: "Tilted", **_NO_STATE},
        ),
        _button("BR", "Right button", 24),
        _button("BL", "Left button", 28),
        _detector("M", "Motion", 32, ("No motion", "Motion"), Observable.MOTION),
        EEPDataField(
            id="V",
            name="Vacation mode",
            offset=36,
            size=4,
            range_enum={
                0: "No change",
                1: "Switched on at the handle",
                2: "Switched off at the handle",
                **_NO_STATE,
            },
        ),
        _scaled(
            "T", "Temperature", 40, 8, 250, (-20, 60), "°C", Observable.TEMPERATURE
        ),
        _scaled("H", "Humidity", 48, 8, 200, (0, 100), "%", Observable.HUMIDITY),
        _scaled(
            "I",
            "Illumination",
            56,
            16,
            60000,
            (0, 60000),
            "lx",
            Observable.ILLUMINATION,
        ),
        _scaled(
            "BS", "Battery state", 72, 5, 20, (0, 100), "%", Observable.BATTERY_LEVEL
        ),
    ],
)

_CONFIGURATION = EEPTelegram(
    name="Configuration report",
    datafields=[
        _switched("VMR", "Vacation mode", 8),
        _switched("HCCR", "Click when the handle is closed", 9),
        _switched("BLCR", "Click when the battery is low", 10),
        _seconds("SUIR", "Sensor update interval", 16, 16, 5),
        _seconds("VBIR", "Blink interval in vacation mode", 32, 8, 3),
    ],
)

_ALWAYS = (Observable.WINDOW_STATE, Observable.BATTERY_LEVEL)
_OPTIONAL = (
    Observable.MOTION,
    Observable.TEMPERATURE,
    Observable.HUMIDITY,
    Observable.ILLUMINATION,
)

EEP_D2_06_01 = EEPSpecification(
    eep=EEP("D2-06-01"),
    name="Multisensor window handle with alarm",
    cmd_offset=0,
    cmd_size=8,
    telegrams={
        0x00: _SENSOR_VALUES,
        0x10: _CONFIGURATION,
        0x20: _log(1, ("PON", "Power-ons"), ("ALL", "Alarms")),
        0x21: _log(
            2,
            ("HMC", "Handle closed"),
            ("HMO", "Handle opened"),
            ("HMT", "Handle tilted"),
        ),
        0x22: _log(3, ("WT", "Window tilted")),
        0x23: _log(4, ("BRP", "Right button pressed"), ("BLP", "Left button pressed")),
    },
    observer_factories=[
        *(pass_through_factory(observable) for observable in (*_ALWAYS, *_OPTIONAL)),
        # the two alarms share one observable: each entity reads its own field
        *(
            pass_through_factory(
                Observable.TAMPER_DETECTED, entity=entity, value_field=field
            )
            for field, entity in _ALARMS.items()
        ),
        *(
            push_button_factory(button_field=field, entity=entity)
            for field, entity in _BUTTONS.items()
        ),
    ],
    entities=[
        *(Entity.for_observable(observable) for observable in _ALWAYS),
        *BUTTON_CONFIG_ENTITIES,
    ],
    optional_entities=[
        *(
            Entity.for_observable(Observable.TAMPER_DETECTED, id=entity)
            for entity in _ALARMS.values()
        ),
        *(
            Entity(
                id=entity,
                observables=frozenset({Observable.BUTTON_EVENT}),
                possible_enum_values=PRESS_RELEASE_EVENTS,
            )
            for entity in _BUTTONS.values()
        ),
        *(Entity.for_observable(observable) for observable in _OPTIONAL),
    ],
)
