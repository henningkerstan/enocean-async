"""D2-14: Multi function sensors.

D2-14-00: Sensor for temperature and humidity, line-powered.
D2-14-24: Outdoor sensor for illumination and energy storage.
D2-14-40: Indoor multisensor with temperature, humidity, illumination and XYZ acceleration.
D2-14-41: The same, with a window contact.
D2-14-53: Leak detector.
D2-14-54: Leak detector with temperature and humidity.

The layout table below is the one of D2-14-40/41; the others are given where they are defined.

Reference: EnOcean Equipment Profiles (EEP), D2-14-41, and the EEP proposal D2-14-40
(version 0.2 of 2018-04-25) in the EEP viewer of the EnOcean Alliance. The EnOcean STM 550
sends D2-14-41 as delivered and D2-14-40 when set to it by NFC.

Telegram layout (9 data bytes = 72 bits):
┌──────┬─────────┬──────────────────────────────────────────────────────────────┐
│ Name │  Bits   │ Description                                                  │
├──────┼─────────┼──────────────────────────────────────────────────────────────┤
│ TMP  │  0– 9   │ Temperature: 0–1000 → -40–60 °C                              │
│ HUM  │ 10–17   │ Relative humidity: 0–200 → 0–100 %                           │
│ ILL  │ 18–34   │ Illumination: 0–100000 lx                                    │
│ ACC  │ 35–36   │ Acceleration status: 0=periodic update, 1/2=threshold 1/2    │
│ ACX  │ 37–46   │ Acceleration X: 0–1000 → -2.5–2.5 g                          │
│ ACY  │ 47–56   │ Acceleration Y: 0–1000 → -2.5–2.5 g                          │
│ ACZ  │ 57–66   │ Acceleration Z: 0–1000 → -2.5–2.5 g                          │
│ CO   │    67   │ D2-14-41 only: window contact, 0=open, 1=closed              │
└──────┴─────────┴──────────────────────────────────────────────────────────────┘
"""

from ...semantics.observable import Observable
from ...semantics.observers.scalar import scalar_factory
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

_OBSERVABLES = (
    Observable.TEMPERATURE,
    Observable.HUMIDITY,
    Observable.ILLUMINATION,
    Observable.ACCELERATION_STATUS,
)

# the three axes share one observable: each entity reads its own field
_AXES = {"ACX": "acceleration_x", "ACY": "acceleration_y", "ACZ": "acceleration_z"}

_DATAFIELDS = [
    EEPDataField(
        id="TMP",
        name="Temperature",
        offset=0,
        size=10,
        range_min=0,
        range_max=1000,
        scale_min_fn=lambda _: -40.0,
        scale_max_fn=lambda _: 60.0,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE,
    ),
    EEPDataField(
        id="HUM",
        name="Relative humidity",
        offset=10,
        size=8,
        range_min=0,
        range_max=200,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
        observable=Observable.HUMIDITY,
    ),
    EEPDataField(
        id="ILL",
        name="Illumination",
        offset=18,
        size=17,
        range_min=0,
        range_max=100000,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100000.0,
        unit_fn=lambda _: "lx",
        observable=Observable.ILLUMINATION,
    ),
    EEPDataField(
        id="ACC",
        name="Acceleration status",
        offset=35,
        size=2,
        range_enum={
            0: "periodic_update",
            1: "threshold_1",
            2: "threshold_2",
        },
        observable=Observable.ACCELERATION_STATUS,
    ),
    EEPDataField(
        id="ACX",
        name="Acceleration X",
        offset=37,
        size=10,
        range_min=0,
        range_max=1000,
        scale_min_fn=lambda _: -2.5,
        scale_max_fn=lambda _: 2.5,
        unit_fn=lambda _: "g",
        observable=Observable.ACCELERATION,
    ),
    EEPDataField(
        id="ACY",
        name="Acceleration Y",
        offset=47,
        size=10,
        range_min=0,
        range_max=1000,
        scale_min_fn=lambda _: -2.5,
        scale_max_fn=lambda _: 2.5,
        unit_fn=lambda _: "g",
        observable=Observable.ACCELERATION,
    ),
    EEPDataField(
        id="ACZ",
        name="Acceleration Z",
        offset=57,
        size=10,
        range_min=0,
        range_max=1000,
        scale_min_fn=lambda _: -2.5,
        scale_max_fn=lambda _: 2.5,
        unit_fn=lambda _: "g",
        observable=Observable.ACCELERATION,
    ),
]

_CONTACT = EEPDataField(
    id="CO",
    name="Window contact",
    offset=67,
    size=1,
    range_enum={0: "Open", 1: "Closed"},
    observable=Observable.CONTACT_STATE,
    true_values=frozenset({0}),
)


def _spec(
    eep: str,
    name: str,
    datafields: list[EEPDataField],
    observables: tuple[Observable, ...],
) -> SimpleProfileSpecification:
    return SimpleProfileSpecification(
        eep=EEP(eep),
        name=name,
        datafields=datafields,
        observers=[
            *(scalar_factory(observable) for observable in observables),
            *(
                scalar_factory(Observable.ACCELERATION, entity_id=e, field_id=f)
                for f, e in _AXES.items()
            ),
        ],
        entities=[
            *(
                Entity(id=observable.value, observables=frozenset({observable}))
                for observable in observables
            ),
            *(
                Entity(id=e, observables=frozenset({Observable.ACCELERATION}))
                for e in _AXES.values()
            ),
        ],
    )


EEP_D2_14_40 = _spec(
    "D2-14-40",
    "Indoor temperature, humidity, XYZ acceleration and illumination sensor",
    _DATAFIELDS,
    _OBSERVABLES,
)

EEP_D2_14_41 = _spec(
    "D2-14-41",
    (
        "Indoor temperature, humidity, XYZ acceleration, illumination sensor "
        "and window contact"
    ),
    [*_DATAFIELDS, _CONTACT],
    (*_OBSERVABLES, Observable.CONTACT_STATE),
)


# ---------------------------------------------------------------------------
# D2-14-00 and D2-14-24: members of the family D2-14-00...24 (submitter: Perfactory), built
# from the parameters of the family. A reserved value or the error value of a sensor
# (501...511 of TMP9, 201...255 of HUM, 100001...131071 of ILL) gives no reading.
# ---------------------------------------------------------------------------


def _temperature_9_bits(offset: int) -> EEPDataField:
    # TMP9: 0...500 for 0...50 °C, 511 = error
    return EEPDataField(
        id="TMP",
        name="Temperature",
        offset=offset,
        size=9,
        range_min=0,
        range_max=500,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 50.0,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE,
    )


def _humidity(offset: int) -> EEPDataField:
    # HUM: 0...200 for 0...100 %; 255 = error, and for D2-14-54 254 = invalid, 255 = not supported
    return EEPDataField(
        id="HUM",
        name="Relative humidity",
        offset=offset,
        size=8,
        range_min=0,
        range_max=200,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
        observable=Observable.HUMIDITY,
    )


def _entities(*observables: Observable) -> list[Entity]:
    return [Entity(id=o.value, observables=frozenset({o})) for o in observables]


EEP_D2_14_00 = SimpleProfileSpecification(
    eep=EEP("D2-14-00"),
    name="Sensor for temperature and humidity, line-powered",
    datafields=[_temperature_9_bits(0), _humidity(9)],
    observers=[
        scalar_factory(Observable.TEMPERATURE),
        scalar_factory(Observable.HUMIDITY),
    ],
    entities=_entities(Observable.TEMPERATURE, Observable.HUMIDITY),
)

# The energy storage status has no observable: the profile leaves what its four steps mean
# to the manual of the device.
EEP_D2_14_24 = SimpleProfileSpecification(
    eep=EEP("D2-14-24"),
    name="Outdoor sensor for illumination and energy storage",
    datafields=[
        EEPDataField(
            id="ILL",
            name="Illumination",
            offset=0,
            size=17,
            range_min=0,
            range_max=100000,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 100000.0,
            unit_fn=lambda _: "lx",
            observable=Observable.ILLUMINATION,
        ),
        EEPDataField(
            id="ES",
            name="Energy storage status",
            offset=17,
            size=2,
            range_enum={0: "High", 1: "Medium", 2: "Low", 3: "Critical"},
        ),
    ],
    observers=[scalar_factory(Observable.ILLUMINATION)],
    entities=_entities(Observable.ILLUMINATION),
)

# ---------------------------------------------------------------------------
# D2-14-53 and D2-14-54: leak detectors (submitter: Echoflex Solutions). A leak sensor error
# gives no value of water_detected. The past leak detection (a leak since the field was reset
# on the device) has no observable.
# ---------------------------------------------------------------------------

_LEAK_FIELDS = [
    EEPDataField(
        id="LD",
        name="Leak detection",
        offset=0,
        size=2,
        range_enum={0: "No leak detected", 1: "Leak detected", 2: "Leak sensor error"},
        observable=Observable.WATER_DETECTED,
        true_values=frozenset({1}),
        false_values=frozenset({0}),
    ),
    EEPDataField(
        id="PLD",
        name="Past leak detection",
        offset=2,
        size=1,
        range_enum={0: "No leak detected", 1: "Leak detected"},
    ),
]

EEP_D2_14_53 = SimpleProfileSpecification(
    eep=EEP("D2-14-53"),
    name="Leak detector",
    datafields=_LEAK_FIELDS,
    observers=[scalar_factory(Observable.WATER_DETECTED)],
    entities=_entities(Observable.WATER_DETECTED),
)

EEP_D2_14_54 = SimpleProfileSpecification(
    eep=EEP("D2-14-54"),
    name="Leak detector with temperature and humidity sensing",
    datafields=[*_LEAK_FIELDS, _temperature_9_bits(3), _humidity(12)],
    observers=[
        scalar_factory(Observable.WATER_DETECTED),
        scalar_factory(Observable.TEMPERATURE),
        scalar_factory(Observable.HUMIDITY),
    ],
    entities=_entities(
        Observable.WATER_DETECTED, Observable.TEMPERATURE, Observable.HUMIDITY
    ),
)

__all__ = [
    "EEP_D2_14_00",
    "EEP_D2_14_24",
    "EEP_D2_14_40",
    "EEP_D2_14_41",
    "EEP_D2_14_53",
    "EEP_D2_14_54",
]
