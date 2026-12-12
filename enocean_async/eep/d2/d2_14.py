"""D2-14: Multi function sensors.

D2-14-40: Indoor multisensor with temperature, humidity, illumination and XYZ acceleration.
D2-14-41: The same, with a window contact.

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

__all__ = ["EEP_D2_14_40", "EEP_D2_14_41"]
