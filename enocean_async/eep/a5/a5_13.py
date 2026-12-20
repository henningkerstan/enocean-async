"""A5-13: Environmental applications: A5-13-01 weather station, A5-13-07 wind sensor, A5-13-08 rain sensor.

A device with A5-13-01 also sends the telegrams of A5-13-02 to A5-13-06 from the same ID; the
identifier in DB0.7...DB0.4 tells them apart. These profiles read the weather station telegram
(identifier 0x1) and the sun intensity telegram of A5-13-02 (identifier 0x2) and ignore the others.
"""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..manufacturer import Manufacturer
from ..message import ValueWithContext
from ..profile import (
    EEPDataField,
    EEPSpecification,
    EEPTelegram,
    Entity,
    SimpleProfileSpecification,
)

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
    observable=Observable.DAYLIGHT,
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


def _spec(eep: EEP, name: str, dawn_max: float, daylight: bool) -> EEPSpecification:
    weather = [
        _scaled("DWS", "Dawn sensor", 0, 0.0, dawn_max, "lx", Observable.ILLUMINATION),
        _TEMPERATURE,
        _WIND_SPEED,
        *([_DAY_NIGHT] if daylight else []),
        _RAIN,
    ]
    # the four illumination fields share one observable: each observer reads its own field
    illumination = {"DWS": "dawn", **_SUN_ENTITIES}
    scalars = [Observable.TEMPERATURE, Observable.WIND_SPEED, Observable.RAIN]
    if daylight:
        scalars.append(Observable.DAYLIGHT)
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
                pass_through_factory(Observable.ILLUMINATION, entity_id=e, field_id=f)
                for f, e in illumination.items()
            ),
            *(pass_through_factory(o) for o in scalars),
        ],
        entities=[
            *(
                Entity(id=e, observables=frozenset({Observable.ILLUMINATION}))
                for e in illumination.values()
            ),
            *(Entity(id=o.value, observables=frozenset({o})) for o in scalars),
        ],
    )


EEP_A5_13_01 = _spec(EEP("A5-13-01"), "Weather station", 999.0, daylight=True)

# Eltako FWS61: the Eltako telegram list gives the last byte of the weather station telegram as
# 0x1A (rain) or 0x18 (no rain) only, so its day/night bit is always 0: the FWS61 reports no day
# or night, and the generic profile would report day all night. The same list scales the dawn
# sensor to 0...1000 lx.
EEP_A5_13_01_ELTAKO = _spec(
    EEP("A5-13-01", Manufacturer.ELTAKO),
    "Weather station (Eltako FWS61)",
    1000.0,
    daylight=False,
)

# A5-13-07: the wind speeds are given in mph, 0...255 for 1...199.9 mph, and given here in m/s
# like every wind speed. The average and the maximum wind speed share one observable: each
# observer reads its own field. The wind direction is one of 16 compass points, from NNE (0)
# clockwise to N (15), and given in degrees.
_MPH = 0.44704  # m/s
_COMPASS_POINTS = "NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW N".split()


def _resolve_wind_direction(
    raw: dict, _scaled: dict, _config: dict
) -> ValueWithContext | None:
    """Give the compass point of the wind direction in degrees: NNE 22.5° ... NNW 337.5°, N 0°."""
    return ValueWithContext(
        name="Wind direction", value=(raw["WD"] + 1) % 16 * 22.5, unit="°"
    )


EEP_A5_13_07 = SimpleProfileSpecification(
    eep=EEP("A5-13-07"),
    name="Wind sensor",
    datafields=[
        EEPDataField(
            id="WD",
            name="Wind direction",
            offset=4,
            size=4,
            range_enum=dict(enumerate(_COMPASS_POINTS)),
        ),
        _scaled(
            "AWS",
            "Average wind speed",
            8,
            1 * _MPH,
            199.9 * _MPH,
            "m/s",
            Observable.WIND_SPEED,
        ),
        _scaled(
            "MWS",
            "Maximum wind speed",
            16,
            1 * _MPH,
            199.9 * _MPH,
            "m/s",
            Observable.WIND_SPEED,
        ),
        EEPDataField(
            id="BS",
            name="Battery status",
            offset=31,
            size=1,
            range_enum={0: "Battery okay", 1: "Battery low"},
            observable=Observable.BATTERY_LOW,
            true_values=frozenset({1}),
        ),
    ],
    semantic_resolvers={Observable.WIND_DIRECTION: _resolve_wind_direction},
    observers=[
        pass_through_factory(
            Observable.WIND_SPEED, entity_id="wind_speed", field_id="AWS"
        ),
        pass_through_factory(
            Observable.WIND_SPEED, entity_id="wind_speed_maximum", field_id="MWS"
        ),
        pass_through_factory(Observable.WIND_DIRECTION),
        pass_through_factory(Observable.BATTERY_LOW),
    ],
    entities=[
        Entity(id="wind_speed", observables=frozenset({Observable.WIND_SPEED})),
        Entity(id="wind_speed_maximum", observables=frozenset({Observable.WIND_SPEED})),
        Entity(id="wind_direction", observables=frozenset({Observable.WIND_DIRECTION})),
        Entity(id="battery_low", observables=frozenset({Observable.BATTERY_LOW})),
    ],
)

# A5-13-08: the device counts rain drops since it started and sends the count with a
# correction of up to ±3.9 %; the rainfall is count × 0.6875 mm × (1 ± correction), as the
# profile gives it. A correction of 40...63 is reserved and gives no rainfall.
_MM_PER_DROP = 0.6875
_RAINFALL_ADJUST_MAX = 39  # 3.9 %


def _resolve_precipitation(
    raw: dict, _scaled: dict, _config: dict
) -> ValueWithContext | None:
    """Give the rainfall in mm from the drop count and its correction."""
    adjust = raw.get("RFA", _RAINFALL_ADJUST_MAX + 1)
    if adjust > _RAINFALL_ADJUST_MAX:
        return None
    sign = 1 if raw.get("RAS") == 1 else -1
    return ValueWithContext(
        name="Rainfall",
        value=raw["RFC"] * _MM_PER_DROP * (1 + sign * adjust / 1000),
        unit="mm",
    )


EEP_A5_13_08 = SimpleProfileSpecification(
    eep=EEP("A5-13-08"),
    name="Rain sensor",
    datafields=[
        EEPDataField(
            id="RAS",
            name="Rainfall adjust sign",
            offset=1,
            size=1,
            range_enum={0: "Negative", 1: "Positive"},
        ),
        EEPDataField(
            id="RFA",
            name="Rainfall adjust",
            offset=2,
            size=6,
            range_min=0,
            range_max=_RAINFALL_ADJUST_MAX,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 3.9,
            unit_fn=lambda _: "%",
        ),
        EEPDataField(
            id="RFC",
            name="Rainfall count",
            offset=8,
            size=16,
            range_min=0,
            range_max=65535,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 65535.0,
        ),
        EEPDataField(
            id="BS",
            name="Battery status",
            offset=31,
            size=1,
            range_enum={0: "Battery okay", 1: "Battery low"},
            observable=Observable.BATTERY_LOW,
            true_values=frozenset({1}),
        ),
    ],
    semantic_resolvers={Observable.PRECIPITATION: _resolve_precipitation},
    observers=[
        pass_through_factory(Observable.PRECIPITATION),
        pass_through_factory(Observable.BATTERY_LOW),
    ],
    entities=[
        Entity(id="precipitation", observables=frozenset({Observable.PRECIPITATION})),
        Entity(id="battery_low", observables=frozenset({Observable.BATTERY_LOW})),
    ],
)
