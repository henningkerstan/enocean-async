"""A5-13: Environmental applications, A5-13-01: Weather station.

A device with A5-13-01 also sends the telegrams of A5-13-02 to A5-13-06 from the same ID; the
identifier in DB0.7...DB0.4 tells them apart. These profiles read the weather station telegram
(identifier 0x1) and the sun intensity telegram of A5-13-02 (identifier 0x2) and ignore the others.
"""

from ...semantics.observable import Observable
from ...semantics.observers.scalar import scalar_factory
from ..id import EEP
from ..manufacturer import Manufacturer
from ..profile import EEPDataField, EEPSpecification, EEPTelegram, Entity

_WEATHER_STATION = 0x1
_SUN_INTENSITY = 0x2

_SUN_ENTITIES = {"SNW": "sun_west", "SNS": "sun_south", "SNE": "sun_east"}


def _scaled(
    id: str,
    name: str,
    offset: int,
    scale_min: float,
    scale_max: float,
    unit: str,
    observable: Observable,
) -> EEPDataField:
    return EEPDataField(
        id=id,
        name=name,
        offset=offset,
        size=8,
        range_min=0,
        range_max=255,
        scale_min_fn=lambda _: scale_min,
        scale_max_fn=lambda _: scale_max,
        unit_fn=lambda _: unit,
        observable=observable,
    )


def _sun(id: str, name: str, offset: int) -> EEPDataField:
    # 0...150 klx, given in lx like every illumination
    return _scaled(id, name, offset, 0.0, 150000.0, "lx", Observable.ILLUMINATION)


_TEMPERATURE = _scaled(
    "TMP", "Outdoor temperature", 8, -40.0, 80.0, "°C", Observable.TEMPERATURE
)
_WIND_SPEED = _scaled("WND", "Wind speed", 16, 0.0, 70.0, "m/s", Observable.WIND_SPEED)
_RAIN = EEPDataField(
    id="RAN",
    name="Rain indication",
    offset=30,
    size=1,
    range_enum={0: "No rain", 1: "Rain"},
    observable=Observable.RAIN,
    true_values=frozenset({1}),
)
_DAY_NIGHT = EEPDataField(
    id="D/N",
    name="Day / Night",
    offset=29,
    size=1,
    range_enum={0: "Day", 1: "Night"},
    observable=Observable.DAY_NIGHT,
    true_values=frozenset({0}),  # day
)

# In the southern hemisphere (HEM = 1) the EEP swaps south for north: the field it calls SNS is
# then the sensor facing north. Entities are fixed per profile, so it is still reported as
# sun_south. The Eltako FWS61 always sends HEM = 0.
_SUN_TELEGRAM = EEPTelegram(
    "Sun intensity",
    [
        _sun("SNW", "Sun – West", 0),
        _sun("SNS", "Sun – South", 8),
        _sun("SNE", "Sun – East", 16),
        EEPDataField(
            id="HEM",
            name="Hemisphere",
            offset=29,
            size=1,
            range_enum={0: "North", 1: "South"},
        ),
    ],
)


def _spec(eep: EEP, name: str, dawn_max: float, day_night: bool) -> EEPSpecification:
    weather = [
        _scaled("DWS", "Dawn sensor", 0, 0.0, dawn_max, "lx", Observable.ILLUMINATION),
        _TEMPERATURE,
        _WIND_SPEED,
        *([_DAY_NIGHT] if day_night else []),
        _RAIN,
    ]
    # the four illumination fields share one observable: each observer reads its own field
    illumination = {"DWS": "dawn", **_SUN_ENTITIES}
    scalars = [Observable.TEMPERATURE, Observable.WIND_SPEED, Observable.RAIN]
    if day_night:
        scalars.append(Observable.DAY_NIGHT)
    return EEPSpecification(
        eep=eep,
        name=name,
        cmd_offset=24,
        cmd_size=4,
        telegrams={
            _WEATHER_STATION: EEPTelegram("Weather station", weather),
            _SUN_INTENSITY: _SUN_TELEGRAM,
        },
        observers=[
            *(
                scalar_factory(Observable.ILLUMINATION, entity_id=e, field_id=f)
                for f, e in illumination.items()
            ),
            *(scalar_factory(o) for o in scalars),
        ],
        entities=[
            *(
                Entity(id=e, observables=frozenset({Observable.ILLUMINATION}))
                for e in illumination.values()
            ),
            *(Entity(id=o.value, observables=frozenset({o})) for o in scalars),
        ],
    )


EEP_A5_13_01 = _spec(EEP("A5-13-01"), "Weather station", 999.0, day_night=True)

# Eltako FWS61: the Eltako telegram list gives the last byte of the weather station telegram as
# 0x1A (rain) or 0x18 (no rain) only, so its day/night bit is always 0: the FWS61 reports no day
# or night, and the generic profile would report day all night. The same list scales the dawn
# sensor to 0...1000 lx.
EEP_A5_13_01_ELTAKO = _spec(
    EEP("A5-13-01", Manufacturer.ELTAKO),
    "Weather station, Eltako variant (FWS61)",
    1000.0,
    day_night=False,
)
