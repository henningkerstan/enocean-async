"""A5-07-02: Occupancy with supply voltage monitor.

Like A5-07-03 without the illumination: the PIR status is one bit in DB0.7, and the supply
voltage is required. Sending "PIR off" (uncertain of occupancy) is optional for a device, so
motion may stay on until the next telegram.
"""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification
from ._supply_voltage import SUPPLY_VOLTAGE_MAX, supply_voltage_resolver

EEP_A5_07_02 = SimpleProfileSpecification(
    eep=EEP("A5-07-02"),
    name="Occupancy with supply voltage monitor",
    datafields=[
        EEPDataField(
            id="SVC",
            name="Supply voltage",
            offset=0,
            size=8,
            range_max=SUPPLY_VOLTAGE_MAX,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 5.0,
            unit_fn=lambda _: "V",
        ),
        EEPDataField(
            id="PIRS",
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
        pass_through_factory(Observable.MOTION),
    ],
    entities=[
        Entity(id="supply_voltage", observables=frozenset({Observable.VOLTAGE})),
        Entity(id="motion", observables=frozenset({Observable.MOTION})),
    ],
)

__all__ = ["EEP_A5_07_02"]
