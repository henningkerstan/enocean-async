"""A5-07-03: Occupancy with supply voltage monitor and 10-bit illumination measurement."""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification
from ._supply_voltage import SUPPLY_VOLTAGE_MAX, supply_voltage_resolver

EEP_A5_07_03 = SimpleProfileSpecification(
    eep=EEP("A5-07-03"),
    name="Occupancy with supply voltage monitor and 10-bit illumination measurement",
    datafields=[
        EEPDataField(
            id="SVC",
            name="Supply voltage",
            offset=0,
            size=8,
            range_min=0,
            range_max=SUPPLY_VOLTAGE_MAX,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 5.0,
            unit_fn=lambda _: "V",
        ),
        EEPDataField(
            id="ILL",
            name="Illumination",
            offset=8,
            size=10,
            range_min=0,
            range_max=1000,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 1000.0,
            unit_fn=lambda _: "lx",
            observable=Observable.ILLUMINATION,
        ),
        EEPDataField(
            id="PIR",
            name="PIR status",
            offset=24,
            size=1,
            range_enum={
                0: "Uncertain of occupancy status",
                1: "Motion detected",
            },
            observable=Observable.MOTION,
            true_values=frozenset({1}),
        ),
    ],
    semantic_resolvers={Observable.VOLTAGE: supply_voltage_resolver("SVC")},
    observers=[
        pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage"),
        pass_through_factory(Observable.ILLUMINATION),
        pass_through_factory(Observable.MOTION),
    ],
    entities=[
        Entity(id="supply_voltage", observables=frozenset({Observable.VOLTAGE})),
        Entity(id="illumination", observables=frozenset({Observable.ILLUMINATION})),
        Entity(id="motion", observables=frozenset({Observable.MOTION})),
    ],
)
