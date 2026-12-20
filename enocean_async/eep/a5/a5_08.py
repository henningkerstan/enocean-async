"""A5-08-XX: Light, temperature and occupancy sensors."""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..manufacturer import Manufacturer
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

_FULL_FACTORIES = [
    pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage"),
    pass_through_factory(Observable.ILLUMINATION),
    pass_through_factory(Observable.TEMPERATURE),
    pass_through_factory(Observable.MOTION),
    pass_through_factory(Observable.BUTTON_EVENT, entity_id="occupancy_button"),
]

_ELTAKO_FACTORIES = [
    pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage"),
    pass_through_factory(Observable.ILLUMINATION),
    pass_through_factory(Observable.MOTION),
]

_FULL_ENTITIES = [
    Entity(id="supply_voltage", observables=frozenset({Observable.VOLTAGE})),
    Entity(id="illumination", observables=frozenset({Observable.ILLUMINATION})),
    Entity(id="temperature", observables=frozenset({Observable.TEMPERATURE})),
    Entity(id="motion", observables=frozenset({Observable.MOTION})),
    Entity(
        id="occupancy_button",
        observables=frozenset({Observable.BUTTON_EVENT}),
        possible_enum_values={Observable.BUTTON_EVENT: frozenset({"pressed"})},
    ),
]

_ELTAKO_ENTITIES = [
    Entity(id="supply_voltage", observables=frozenset({Observable.VOLTAGE})),
    Entity(id="illumination", observables=frozenset({Observable.ILLUMINATION})),
    Entity(id="motion", observables=frozenset({Observable.MOTION})),
]


class _EEP_A5_08(SimpleProfileSpecification):
    def __init__(
        self, _type: int, ill_max: float, temp_min: float, temp_max: float
    ) -> None:
        super().__init__(
            eep=EEP(f"A5-08-{_type:02X}"),
            name=f"Light, temperature and occupancy sensor, range 0lx to {ill_max}lx, {temp_min}°C to {temp_max}°C and occupancy button",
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
                    id="ILL",
                    name="Illumination",
                    offset=8,
                    size=8,
                    scale_min_fn=lambda _: 0,
                    scale_max_fn=lambda _: ill_max,
                    unit_fn=lambda _: "lx",
                    observable=Observable.ILLUMINATION,
                ),
                EEPDataField(
                    id="TMP",
                    name="Temperature",
                    offset=16,
                    size=8,
                    scale_min_fn=lambda _: temp_min,
                    scale_max_fn=lambda _: temp_max,
                    unit_fn=lambda _: "°C",
                    observable=Observable.TEMPERATURE,
                ),
                EEPDataField(
                    id="PIRS",
                    name="PIR status",
                    offset=30,
                    size=1,
                    range_enum={
                        0: "motion",
                        1: "no motion",
                    },
                    observable=Observable.MOTION,
                    true_values=frozenset({0}),
                ),
                EEPDataField(
                    id="OCC",
                    name="Occupancy button",
                    offset=31,
                    size=1,
                    range_enum={
                        0: "pressed",
                        1: "released",
                    },
                    # a press is reported in the telegram it triggers
                    observable=Observable.BUTTON_EVENT,
                    observable_values={0: "pressed"},
                ),
            ],
            observers=_FULL_FACTORIES,
            entities=_FULL_ENTITIES,
        )


EEP_A5_08_01 = _EEP_A5_08(_type=0x01, ill_max=510, temp_min=0.0, temp_max=51.0)
EEP_A5_08_02 = _EEP_A5_08(_type=0x02, ill_max=1020, temp_min=0.0, temp_max=51.0)
EEP_A5_08_03 = _EEP_A5_08(_type=0x03, ill_max=1530, temp_min=-30.0, temp_max=50.0)

# Eltako devices that send this variant: FABH65S, FBH65, FBH65S, FBH65TF, FBH65SB, FBH55SB,
# FBHF65SB, F4USM61B.
EEP_A5_08_01_ELTAKO = SimpleProfileSpecification(
    eep=EEP("A5-08-01", Manufacturer.ELTAKO),
    name="Light and occupancy sensor, range 0lx to 510lx (Eltako FABH65S and others)",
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
            id="ILL",
            name="Illumination",
            offset=8,
            size=8,
            scale_min_fn=lambda _: 0,
            scale_max_fn=lambda _: 510,
            unit_fn=lambda _: "lx",
            observable=Observable.ILLUMINATION,
        ),
        EEPDataField(
            id="PIRS",
            name="PIR status",
            offset=24,
            size=8,
            range_enum={
                0x0D: "motion",
                0x0F: "no motion",
            },
            observable=Observable.MOTION,
            true_values=frozenset({0x0D}),
        ),
    ],
    observers=_ELTAKO_FACTORIES,
    entities=_ELTAKO_ENTITIES,
)


# Eltako FBHT55ESB: motion, brightness and temperature. Its factory protocol "A5-08-01 FBH" sends
# DB0 0x0D for motion and 0x0F for no motion; its protocol "A5-08-01 EnOcean" sends 0x08 and
# 0x0A. Both have the PIR status in DB0.1, and DB0.0 is no occupancy button in either (0 in the
# second, which A5-08-01 would read as "pressed"). The manual gives DB1 as temperature 0–50 °C
# for the FBH protocol (A5-08-01: 0–51 °C); that the EnOcean protocol uses the same scale is
# assumed. Eltako manual FBHT55ESB, 30 055 527 - 2; telegrams captured from a device.
EEP_A5_08_01_ELTAKO_FBHT55ESB = SimpleProfileSpecification(
    eep=EEP("A5-08-01.ELTAKO.FBHT55ESB"),
    name="Motion, brightness and temperature sensor (Eltako FBHT55ESB)",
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
            id="ILL",
            name="Illumination",
            offset=8,
            size=8,
            scale_min_fn=lambda _: 0,
            scale_max_fn=lambda _: 510,
            unit_fn=lambda _: "lx",
            observable=Observable.ILLUMINATION,
        ),
        EEPDataField(
            id="TMP",
            name="Temperature",
            offset=16,
            size=8,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 50.0,
            unit_fn=lambda _: "°C",
            observable=Observable.TEMPERATURE,
        ),
        EEPDataField(
            id="PIRS",
            name="PIR status",
            offset=30,
            size=1,
            range_enum={0: "motion", 1: "no motion"},
            observable=Observable.MOTION,
            true_values=frozenset({0}),
        ),
    ],
    observers=[
        pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage"),
        pass_through_factory(Observable.ILLUMINATION),
        pass_through_factory(Observable.TEMPERATURE),
        pass_through_factory(Observable.MOTION),
    ],
    entities=[
        Entity(id="supply_voltage", observables=frozenset({Observable.VOLTAGE})),
        Entity(id="illumination", observables=frozenset({Observable.ILLUMINATION})),
        Entity(id="temperature", observables=frozenset({Observable.TEMPERATURE})),
        Entity(id="motion", observables=frozenset({Observable.MOTION})),
    ],
)
