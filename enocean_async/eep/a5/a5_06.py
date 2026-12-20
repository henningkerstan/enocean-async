"""A5-06-XX: Light sensors."""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..manufacturer import Manufacturer
from ..message import ValueWithContext
from ..profile import EEPDataField, Entity, SimpleProfileSpecification


def _a5_06_illumination_resolver(
    raw: dict[str, int], scaled: dict[str, ValueWithContext], _config: dict
) -> ValueWithContext | None:
    """Select the illumination value for standard A5-06 variants using the RS range-select field."""
    rs = raw.get("RS")
    ill1 = scaled.get("ILL1")
    ill2 = scaled.get("ILL2")
    if rs is not None:
        return ill1 if rs == 0 else ill2

    return ill2 or ill1


def _a5_06_eltako_illumination_resolver(
    raw: dict[str, int], scaled: dict[str, ValueWithContext], _config: dict
) -> ValueWithContext | None:
    """Select the illumination value for the Eltako A5-06-01 variant.

    Uses ILL1 (low range) when ILL2 is at its minimum raw value (0), otherwise ILL2 (high range).
    """
    ill1 = scaled.get("ILL1")
    ill2 = scaled.get("ILL2")
    if ill2 is not None and raw.get("ILL2", 1) == 0:
        return ill1
    return ill2 or ill1


_ILL_FACTORY = [pass_through_factory(Observable.ILLUMINATION)]
_ILL_ENTITY = [
    Entity(id="illumination", observables=frozenset({Observable.ILLUMINATION}))
]
_SVC_ILL_FACTORY = [
    pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage"),
    *_ILL_FACTORY,
]
_SVC_ILL_ENTITY = [
    Entity(id="supply_voltage", observables=frozenset({Observable.VOLTAGE})),
    *_ILL_ENTITY,
]


class _EEP_A5_06(SimpleProfileSpecification):
    def __init__(
        self,
        _type: int,
        ill2_min: float,
        ill2_max: float,
        ill1_min: float,
        ill1_max: float,
    ) -> None:
        super().__init__(
            eep=EEP(f"A5-06-{_type:02X}"),
            name=f"Light sensor, range {min(ill1_min, ill2_min)}lx to {max(ill1_max, ill2_max)}lx",
            datafields=[
                EEPDataField(
                    id="SVC",
                    name="Supply voltage",
                    offset=0,
                    size=8,
                    scale_min_fn=lambda _: 0.0,
                    scale_max_fn=lambda _: 5.1,
                    unit_fn=lambda _: "V",
                    observable=Observable.VOLTAGE,
                ),
                EEPDataField(
                    id="ILL2",
                    name="Illumination",
                    offset=8,
                    size=8,
                    scale_min_fn=lambda _: ill2_min,
                    scale_max_fn=lambda _: ill2_max,
                    unit_fn=lambda _: "lx",
                ),
                EEPDataField(
                    id="ILL1",
                    name="Illumination",
                    offset=16,
                    size=8,
                    scale_min_fn=lambda _: ill1_min,
                    scale_max_fn=lambda _: ill1_max,
                    unit_fn=lambda _: "lx",
                ),
                EEPDataField(
                    id="RS",
                    name="Range select",
                    offset=31,
                    size=1,
                    range_enum={
                        0: "Use ILL1",
                        1: "Use ILL2",
                    },
                ),
            ],
            semantic_resolvers={Observable.ILLUMINATION: _a5_06_illumination_resolver},
            observers=_SVC_ILL_FACTORY,
            entities=_SVC_ILL_ENTITY,
        )


EEP_A5_06_01 = _EEP_A5_06(
    _type=0x01, ill2_min=300.0, ill2_max=30000.0, ill1_min=600.0, ill1_max=60000.0
)
EEP_A5_06_02 = _EEP_A5_06(
    _type=0x02, ill2_min=0.0, ill2_max=510.0, ill1_min=0.0, ill1_max=1020.0
)
EEP_A5_06_05 = _EEP_A5_06(
    _type=0x05, ill2_min=0.0, ill2_max=5100.0, ill1_min=0.0, ill1_max=10200.0
)

EEP_A5_06_03 = SimpleProfileSpecification(
    eep=EEP(f"A5-06-03"),
    name=f"Light sensor, 10-bit measurement, range 0lx to 1000lx",
    datafields=[
        EEPDataField(
            id="SVC",
            name="Supply voltage",
            offset=0,
            size=8,
            range_max=250,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 5.0,
            unit_fn=lambda _: "V",
            observable=Observable.VOLTAGE,
        ),
        EEPDataField(
            id="ILL",
            name="Illumination",
            offset=8,
            size=10,
            range_max=1000,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 1000.0,
            unit_fn=lambda _: "lx",
            observable=Observable.ILLUMINATION,
        ),
    ],
    observers=_SVC_ILL_FACTORY,
    entities=_SVC_ILL_ENTITY,
)

EEP_A5_06_04 = SimpleProfileSpecification(
    eep=EEP(f"A5-06-04"),
    name=f"Curtain wall brightness sensor",
    datafields=[
        EEPDataField(
            id="TEMP",
            name="Ambient temperature",
            offset=0,
            size=8,
            scale_min_fn=lambda _: -20.0,
            scale_max_fn=lambda _: 60.0,
            unit_fn=lambda _: "°C",
            observable=Observable.TEMPERATURE,
        ),
        EEPDataField(
            id="ILL",
            name="Illuminance",
            offset=8,
            size=16,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 65535.0,
            unit_fn=lambda _: "lx",
            observable=Observable.ILLUMINATION,
        ),
        EEPDataField(
            id="SV",
            name="Energy storage",
            offset=24,
            size=4,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 100.0,
            unit_fn=lambda _: "%",
        ),
        EEPDataField(
            id="TMPAV",
            name="Temperature availability",
            offset=30,
            size=1,
            range_enum={
                0: "Temperature unavailable",
                1: "Temperature available",
            },
        ),
        EEPDataField(
            id="ENAV",
            name="Energy storage availability",
            offset=31,
            size=1,
            range_enum={
                0: "Energy storage unavailable",
                1: "Energy storage available",
            },
        ),
    ],
    observers=[
        pass_through_factory(Observable.ILLUMINATION),
        pass_through_factory(Observable.TEMPERATURE),
    ],
    entities=[
        Entity(id="illumination", observables=frozenset({Observable.ILLUMINATION})),
        Entity(id="temperature", observables=frozenset({Observable.TEMPERATURE})),
    ],
)

# Eltako devices that send this variant: FAH65S, FIH65S, and the FHD60SB in its FAH mode.
EEP_A5_06_01_ELTAKO = SimpleProfileSpecification(
    eep=EEP("A5-06-01", Manufacturer.ELTAKO),
    name="Light sensor, range 0lx to 100lx and 300lx to 30000lx (Eltako FAH65S and others)",
    datafields=[
        EEPDataField(
            id="ILL1",
            name="Illumination",
            offset=0,
            size=8,
            # Eltako "Inhalte der Eltako-Funktelegramme" (FAH65S, p. T-11):
            # DB3 holds 0–100 lx as the raw values 0–100, not 0–255. An FHD60SB sent up to
            # 106 with DB2 = 0x00; such values are read at 1 lx per step as well.
            range_max=100,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 100.0,
            unit_fn=lambda _: "lx",
        ),
        EEPDataField(
            id="ILL2",
            name="Illumination",
            offset=8,
            size=8,
            scale_min_fn=lambda _: 300.0,
            scale_max_fn=lambda _: 30000.0,
            unit_fn=lambda _: "lx",
        ),
    ],
    semantic_resolvers={Observable.ILLUMINATION: _a5_06_eltako_illumination_resolver},
    observers=_ILL_FACTORY,
    entities=_ILL_ENTITY,
)

__all__ = [
    "EEP_A5_06_01",
    "EEP_A5_06_01_ELTAKO",
    "EEP_A5_06_02",
    "EEP_A5_06_03",
    "EEP_A5_06_04",
    "EEP_A5_06_05",
]
