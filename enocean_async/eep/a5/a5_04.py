"""A5-04-XX: Temperature and humidity sensors."""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

_TEMP_HUM_FACTORIES = [
    pass_through_factory(Observable.HUMIDITY),
    pass_through_factory(Observable.TEMPERATURE),
]

_TEMP_HUM_ENTITIES = [
    Entity(id="humidity", observables=frozenset({Observable.HUMIDITY})),
    Entity(id="temperature", observables=frozenset({Observable.TEMPERATURE})),
]


class _EEP_A5_04_01_02(SimpleProfileSpecification):
    def __init__(self, _type: int, min_temp: float, max_temp: float) -> None:
        super().__init__(
            eep=EEP(f"A5-04-{_type:02X}"),
            name=f"Temperature and humidity sensor, range {min_temp}°C to {max_temp}°C and 0% to 100%",
            datafields=[
                EEPDataField(
                    id="HUM",
                    name="Humidity",
                    offset=8,
                    size=8,
                    range_min=0,
                    range_max=250,
                    scale_min_fn=lambda _: 0.0,
                    scale_max_fn=lambda _: 100.0,
                    unit_fn=lambda _: "%",
                    observable=Observable.HUMIDITY,
                ),
                EEPDataField(
                    id="TMP",
                    name="Temperature",
                    offset=16,
                    size=8,
                    range_min=0,
                    range_max=250,
                    scale_min_fn=lambda _: min_temp,
                    scale_max_fn=lambda _: max_temp,
                    unit_fn=lambda _: "°C",
                    observable=Observable.TEMPERATURE,
                ),
                EEPDataField(
                    id="TSN",
                    name="Temperature sensor availability",
                    offset=30,
                    size=1,
                    range_enum={
                        0: "Not available",
                        1: "Available",
                    },
                ),
            ],
            observers=_TEMP_HUM_FACTORIES,
            entities=_TEMP_HUM_ENTITIES,
        )


EEP_A5_04_01 = _EEP_A5_04_01_02(_type=0x01, min_temp=0.0, max_temp=40.0)
EEP_A5_04_02 = _EEP_A5_04_01_02(_type=0x02, min_temp=-20.0, max_temp=60.0)
EEP_A5_04_03 = SimpleProfileSpecification(
    eep=EEP(f"A5-04-03"),
    name="Temperature and humidity sensor, range -20°C to 60°C 10bit-measurement and 0% to 100%",
    datafields=[
        EEPDataField(
            id="HUM",
            name="Humidity",
            offset=0,
            size=8,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 100.0,
            unit_fn=lambda _: "%",
            observable=Observable.HUMIDITY,
        ),
        EEPDataField(
            id="TMP",
            name="Temperature",
            offset=14,
            size=10,
            scale_min_fn=lambda _: -20.0,
            scale_max_fn=lambda _: 60.0,
            unit_fn=lambda _: "°C",
            observable=Observable.TEMPERATURE,
        ),
        EEPDataField(
            id="TTP",
            name="Telegram type",
            # DB0.0 (EEP 2.6.8, A5-04-03)
            offset=31,
            size=1,
            range_enum={
                0: "Heartbeat",
                1: "Event triggered",
            },
        ),
    ],
    observers=_TEMP_HUM_FACTORIES,
    entities=_TEMP_HUM_ENTITIES,
)


# The IP representation of the profile gives steps of 0.5 % and 0.1 K. The table's scale
# column gives 0 % ... 100 % and -40 °C ... +120 °C for raw values up to 199 and 1599, which
# cannot both hold; the steps are taken, so the highest values are 99.5 % and 119.9 °C.
EEP_A5_04_04 = SimpleProfileSpecification(
    eep=EEP("A5-04-04"),
    name="Temperature and humidity sensor, range -40°C to 120°C 12bit-measurement and 0% to 100%",
    datafields=[
        EEPDataField(
            id="HUM",
            name="Humidity",
            offset=0,
            size=8,
            range_min=0,
            range_max=199,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 99.5,
            unit_fn=lambda _: "%",
            observable=Observable.HUMIDITY,
        ),
        EEPDataField(
            id="TMP",
            name="Temperature",
            offset=12,
            size=12,
            range_min=0,
            range_max=1599,
            scale_min_fn=lambda _: -40.0,
            scale_max_fn=lambda _: 119.9,
            unit_fn=lambda _: "°C",
            observable=Observable.TEMPERATURE,
        ),
    ],
    observers=_TEMP_HUM_FACTORIES,
    entities=_TEMP_HUM_ENTITIES,
)


__all__ = ["EEP_A5_04_01", "EEP_A5_04_02", "EEP_A5_04_03", "EEP_A5_04_04"]
