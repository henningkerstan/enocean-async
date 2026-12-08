"""D2-14-41: Indoor multisensor with window contact."""

from ...semantics.observable import Observable
from ...semantics.observers.scalar import scalar_factory
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

_OBSERVABLES = (
    Observable.TEMPERATURE,
    Observable.HUMIDITY,
    Observable.ILLUMINATION,
    Observable.ACCELERATION_STATUS,
    Observable.CONTACT_STATE,
)

# the three axes share one observable: each entity reads its own field
_AXES = {"ACX": "acceleration_x", "ACY": "acceleration_y", "ACZ": "acceleration_z"}

EEP_D2_14_41 = SimpleProfileSpecification(
    eep=EEP("D2-14-41"),
    name=(
        "Indoor temperature, humidity, XYZ acceleration, illumination sensor "
        "and window contact"
    ),
    datafields=[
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
        EEPDataField(
            id="CO",
            name="Window contact",
            offset=67,
            size=1,
            range_enum={0: "Open", 1: "Closed"},
            observable=Observable.CONTACT_STATE,
            true_values=frozenset({0}),
        ),
    ],
    observers=[
        *(scalar_factory(observable) for observable in _OBSERVABLES),
        *(
            scalar_factory(Observable.ACCELERATION, entity_id=e, field_id=f)
            for f, e in _AXES.items()
        ),
    ],
    entities=[
        *(
            Entity(id=observable.value, observables=frozenset({observable}))
            for observable in _OBSERVABLES
        ),
        *(
            Entity(id=e, observables=frozenset({Observable.ACCELERATION}))
            for e in _AXES.values()
        ),
    ],
)

__all__ = ["EEP_D2_14_41"]
