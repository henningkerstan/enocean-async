"""A5-13: Environmental applications: A5-13-01 weather station, A5-13-02 sun intensity,
A5-13-07 wind sensor, A5-13-08 rain sensor.

A device with A5-13-01 also sends the telegrams of A5-13-02 to A5-13-06 from the same ID; the
identifier in DB0.7...DB0.4 tells them apart. A5-13-01 reads the weather station telegram
(identifier 0x1) and the sun intensity telegram of A5-13-02 (identifier 0x2) and ignores the
others. A5-13-02 is for a device taught in with it, and reads the sun intensity telegram only.
"""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ...semantics.types import DeviceConfig
from ..id import EEP
from ..manufacturer import Manufacturer
from ..message import DecodedValues, RawValues, ValueWithContext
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
        observer_factories=[
            *(
                pass_through_factory(Observable.ILLUMINATION, entity=e, value_field=f)
                for f, e in illumination.items()
            ),
            *(pass_through_factory(o) for o in scalars),
        ],
        entities=[
            *(
                Entity.for_observable(Observable.ILLUMINATION, id=e)
                for e in illumination.values()
            ),
            *(Entity.for_observable(o) for o in scalars),
        ],
    )


EEP_A5_13_01 = _spec(EEP("A5-13-01"), "Weather station", 999.0, daylight=True)

EEP_A5_13_02 = EEPSpecification(
    eep=EEP("A5-13-02"),
    name="Sun intensity",
    cmd_offset=24,
    cmd_size=4,
    telegrams={_SUN_INTENSITY: _SUN_TELEGRAM},
    # the three sun fields share one observable: each observer reads its own field
    observer_factories=[
        pass_through_factory(Observable.ILLUMINATION, entity=e, value_field=f)
        for f, e in _SUN_ENTITIES.items()
    ],
    entities=[
        Entity.for_observable(Observable.ILLUMINATION, id=e)
        for e in _SUN_ENTITIES.values()
    ],
)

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


def _wind_direction(
    raw: RawValues, _decoded: DecodedValues, _config: DeviceConfig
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
    computed_observables={Observable.WIND_DIRECTION: _wind_direction},
    observer_factories=[
        pass_through_factory(
            Observable.WIND_SPEED, entity="wind_speed", value_field="AWS"
        ),
        pass_through_factory(
            Observable.WIND_SPEED, entity="wind_speed_maximum", value_field="MWS"
        ),
        pass_through_factory(Observable.WIND_DIRECTION),
        pass_through_factory(Observable.BATTERY_LOW),
    ],
    entities=[
        Entity.for_observable(Observable.WIND_SPEED),
        Entity.for_observable(Observable.WIND_SPEED, id="wind_speed_maximum"),
        Entity.for_observable(Observable.WIND_DIRECTION),
        Entity.for_observable(Observable.BATTERY_LOW),
    ],
)

# A5-13-08: the device counts rain drops since it started and sends the count with a
# correction of up to ±3.9 %; the rainfall is count × 0.6875 mm × (1 ± correction), as the
# profile gives it. A correction of 40...63 is reserved and gives no rainfall.
_MM_PER_DROP = 0.6875
_RAINFALL_ADJUST_MAX = 39  # 3.9 %


def _precipitation(
    raw: RawValues, _decoded: DecodedValues, _config: DeviceConfig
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
    computed_observables={Observable.PRECIPITATION: _precipitation},
    entities=[
        Entity.for_observable(Observable.PRECIPITATION),
        Entity.for_observable(Observable.BATTERY_LOW),
    ],
)
