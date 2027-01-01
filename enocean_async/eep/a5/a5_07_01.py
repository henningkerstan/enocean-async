"""A5-07-01: Occupancy with supply voltage monitor.

Reference: EnOcean Equipment Profiles (EEP), A5-07-01. Used e.g. by the Eltako FB65B
(Eltako manual FB65B, 30 065 470 - 1: DB1=0xC8 for semi-automatic and 0xFF for fully
automatic motion detection, DB0=0x08).

The PIR status counts as motion from 128 up. The supply voltage is optional: a flag (SVA) says
whether the device sends it, and values above 250 are reserved for error codes and give none.
"""

from ...semantics.observable import Observable
from ...semantics.types import DeviceConfig
from ..id import EEP
from ..message import DecodedValues, RawValues, ValueWithContext
from ..profile import EEPDataField, Entity, SimpleProfileSpecification
from ._supply_voltage import SUPPLY_VOLTAGE_MAX

_PIR_ON = frozenset(range(128, 256))


def _voltage_if_supported(
    raw: RawValues, decoded: DecodedValues, _config: DeviceConfig
) -> ValueWithContext | None:
    """Give the supply voltage only if the device supports it and reports no error code."""
    if raw["SVA"] != 1 or raw["SVC"] > SUPPLY_VOLTAGE_MAX:
        return None
    return decoded["SVC"]


EEP_A5_07_01 = SimpleProfileSpecification(
    eep=EEP("A5-07-01"),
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
            offset=16,
            size=8,
            observable=Observable.MOTION,
            true_values=_PIR_ON,
        ),
        EEPDataField(
            id="LRNB",
            name="LRN bit",
            offset=28,
            size=1,
            range_enum={0: "Teach-in telegram", 1: "Data telegram"},
        ),
        EEPDataField(
            id="SVA",
            name="Supply voltage availability",
            offset=31,
            size=1,
            range_enum={
                0: "Supply voltage is not supported",
                1: "Supply voltage is supported",
            },
        ),
    ],
    computed_observables={Observable.VOLTAGE: _voltage_if_supported},
    entities=[
        Entity.for_observable(Observable.VOLTAGE, id="supply_voltage"),
        Entity.for_observable(Observable.MOTION),
    ],
)

__all__ = ["EEP_A5_07_01"]
