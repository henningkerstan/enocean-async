"""D2-14: Multi function sensors.

D2-14-00...24: A family of indoor and outdoor sensors built from the same parameters.
D2-14-30: Smoke detector with temperature, humidity and an analysis of the air.
D2-14-40: Indoor multisensor with temperature, humidity, illumination and XYZ acceleration.
D2-14-41: The same, with a window contact.
D2-14-53: Leak detector.
D2-14-54: Leak detector with temperature and humidity.

Reference: EnOcean Equipment Profiles (EEP), D2-14-41, and the EEP proposal D2-14-40
(version 0.2 of 2018-04-25) in the EEP viewer of the EnOcean Alliance. The EnOcean STM 550
sends D2-14-41 as delivered and D2-14-40 when set to it by NFC.

The acceleration status tells whether the change of the acceleration exceeded a threshold that is
set in the device (by NFC) since the previous telegram: the STM 550 manual lists it as "above /
below threshold", like the vibration detector of A5-14-05 that the same sensor can send instead.
It is not the reason for the telegram: an Eltako FMS55ESB turned over between two telegrams sent
none of its own, and its next regular telegram said "threshold 1 exceeded". So it is
``vibration``: True for either threshold, False for "periodic update" (none exceeded); which
threshold stays in ``decoded``.

D2-14-40/41 report the acceleration along each axis in g, from −2.5 to 2.5 g; D2-14-41 adds the
window contact after them.
"""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

_OBSERVABLES = (
    Observable.TEMPERATURE,
    Observable.HUMIDITY,
    Observable.ILLUMINATION,
    Observable.VIBRATION,
)

# the three axes share one observable: each entity reads its own field
_AXES = {"ACX": "acceleration_x", "ACY": "acceleration_y", "ACZ": "acceleration_z"}

_DATAFIELDS = [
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
            0: "Periodic update",
            1: "Threshold 1 exceeded",
            2: "Threshold 2 exceeded",
        },
        observable=Observable.VIBRATION,
        true_values=frozenset({1, 2}),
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
]

_CONTACT = EEPDataField(
    id="CO",
    name="Window contact",
    offset=67,
    size=1,
    range_enum={0: "Open", 1: "Closed"},
    observable=Observable.CONTACT_STATE,
    true_values=frozenset({0}),
)


def _spec(
    eep: str,
    name: str,
    datafields: list[EEPDataField],
    observables: tuple[Observable, ...],
) -> SimpleProfileSpecification:
    return SimpleProfileSpecification(
        eep=EEP(eep),
        name=name,
        datafields=datafields,
        observer_factories=[
            *(pass_through_factory(observable) for observable in observables),
            *(
                pass_through_factory(Observable.ACCELERATION, entity=e, value_field=f)
                for f, e in _AXES.items()
            ),
        ],
        entities=[
            *(Entity.for_observable(observable) for observable in observables),
            *(
                Entity.for_observable(Observable.ACCELERATION, id=e)
                for e in _AXES.values()
            ),
        ],
    )


EEP_D2_14_40 = _spec(
    "D2-14-40",
    "Indoor temperature, humidity, XYZ acceleration and illumination sensor",
    _DATAFIELDS,
    _OBSERVABLES,
)

EEP_D2_14_41 = _spec(
    "D2-14-41",
    (
        "Indoor temperature, humidity, XYZ acceleration, illumination sensor "
        "and window contact"
    ),
    [*_DATAFIELDS, _CONTACT],
    (*_OBSERVABLES, Observable.CONTACT_STATE),
)


# ---------------------------------------------------------------------------
# D2-14-00...24: a family of indoor and outdoor sensors (submitter: Perfactory). Each member
# sends some of the family's parameters, one after the other from offset 0. A reserved value or
# the error value of a sensor gives no reading.
#
# Decoded, but without an observable: the energy storage status (the profile leaves what its
# four steps mean to the manual of the device) and the freely programmable buttons A and B (a
# state that the device also sends periodically, not an event).
# ---------------------------------------------------------------------------


def _temperature_9_bits(
    offset: int, low: float = 0.0, high: float = 50.0
) -> EEPDataField:
    # TMP9: 0...500 for the range of the type, 501...510 reserved, 511 = error
    return EEPDataField(
        id="TMP",
        name="Temperature",
        offset=offset,
        size=9,
        range_min=0,
        range_max=500,
        scale_min_fn=lambda _: low,
        scale_max_fn=lambda _: high,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE,
    )


def _humidity(offset: int) -> EEPDataField:
    # HUM: 0...200 for 0...100 %; 255 = error, and for D2-14-54 254 = invalid, 255 = not supported
    return EEPDataField(
        id="HUM",
        name="Relative humidity",
        offset=offset,
        size=8,
        range_min=0,
        range_max=200,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
        observable=Observable.HUMIDITY,
    )


def _byte_scaled(
    id: str, name: str, offset: int, high: float, unit: str, observable: Observable
) -> EEPDataField:
    # 0...250 linear, 251...254 reserved, 255 = error
    return EEPDataField(
        id=id,
        name=name,
        offset=offset,
        size=8,
        range_min=0,
        range_max=250,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: high,
        unit_fn=lambda _: unit,
        observable=observable,
    )


def _illumination(offset: int) -> EEPDataField:
    # ILL: 0...100000 lx, 100001...131070 reserved, 131071 = error
    return EEPDataField(
        id="ILL",
        name="Illumination",
        offset=offset,
        size=17,
        range_min=0,
        range_max=100000,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100000.0,
        unit_fn=lambda _: "lx",
        observable=Observable.ILLUMINATION,
    )


def _voc(offset: int) -> EEPDataField:
    return _byte_scaled(
        "VOC",
        "VOC in CO2 equivalents",
        offset,
        2000.0,
        "ppm",
        Observable.VOC_CO2_EQUIVALENT,
    )


def _tvoc(offset: int) -> EEPDataField:
    return _byte_scaled("TVOC", "TVOC", offset, 1150.0, "ppb", Observable.TVOC)


def _co2(offset: int, high: float = 2000.0) -> EEPDataField:
    return _byte_scaled("CO2", "CO2", offset, high, "ppm", Observable.CO2)


def _barometer(offset: int) -> EEPDataField:
    # BAR: 0...500, 501...510 reserved, 511 = error. The table of the family's parameters gives
    # 600...1000 hPa, the pages of D2-14-0F, 1C and 1D give 600...1100 hPa; the latter is taken,
    # as it gives steps of exactly 1 hPa.
    return EEPDataField(
        id="BAR",
        name="Barometer",
        offset=offset,
        size=9,
        range_min=0,
        range_max=500,
        scale_min_fn=lambda _: 600.0,
        scale_max_fn=lambda _: 1100.0,
        unit_fn=lambda _: "hPa",
        observable=Observable.ATMOSPHERIC_PRESSURE,
    )


def _presence(offset: int) -> EEPDataField:
    # "not detectable" and an error of the presence detector give no value
    return EEPDataField(
        id="PR",
        name="Presence detector",
        offset=offset,
        size=2,
        range_enum={
            0: "Present",
            1: "Not present",
            2: "Not detectable",
            3: "Presence detector error",
        },
        observable=Observable.OCCUPANCY,
        true_values=frozenset({0}),
        false_values=frozenset({1}),
    )


def _button(id: str, letter: str, offset: int) -> EEPDataField:
    return EEPDataField(
        id=id,
        name=f"Button {letter}",
        offset=offset,
        size=2,
        range_enum={
            0: f"Button {letter} released",
            1: f"Button {letter} pressed",
            3: f"Button {letter} error (state not detectable)",
        },
    )


def _energy_storage(offset: int) -> EEPDataField:
    return EEPDataField(
        id="ES",
        name="Energy storage status",
        offset=offset,
        size=2,
        range_enum={0: "High", 1: "Medium", 2: "Low", 3: "Critical"},
    )


def _entities(*observables: Observable) -> list[Entity]:
    return [Entity.for_observable(o) for o in observables]


def _family_member(
    type_: int, name: str, datafields: list[EEPDataField]
) -> SimpleProfileSpecification:
    observables = [f.observable for f in datafields if f.observable is not None]
    return SimpleProfileSpecification(
        eep=EEP(f"D2-14-{type_:02X}"),
        name=name,
        datafields=datafields,
        entities=_entities(*observables),
    )


_LINE = ", line-powered"
_OUTDOOR = (-40.0, 60.0)  # temperature range of the outdoor sensors

EEP_D2_14_00 = _family_member(
    0x00,
    "Sensor for temperature and humidity" + _LINE,
    [_temperature_9_bits(0), _humidity(9)],
)
# The title of the profile also names illumination, but neither its layout nor the family
# table has it.
EEP_D2_14_01 = _family_member(
    0x01,
    "Sensor for temperature, humidity and buttons A and B" + _LINE,
    [
        _temperature_9_bits(0),
        _humidity(9),
        _button("BA", "A", 17),
        _button("BB", "B", 19),
    ],
)
EEP_D2_14_02 = _family_member(0x02, "Sensor for VOC" + _LINE, [_voc(0)])
EEP_D2_14_03 = _family_member(
    0x03,
    "Sensor for temperature, humidity and VOC" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _voc(17)],
)
EEP_D2_14_04 = _family_member(
    0x04,
    "Sensor for temperature, humidity and illumination" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _illumination(17)],
)
EEP_D2_14_05 = _family_member(
    0x05,
    "Sensor for temperature, humidity, illumination and VOC" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _illumination(17), _voc(34)],
)
EEP_D2_14_06 = _family_member(0x06, "Sensor for CO2" + _LINE, [_co2(0)])
EEP_D2_14_07 = _family_member(
    0x07,
    "Sensor for temperature, humidity and CO2" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _co2(17)],
)
EEP_D2_14_08 = _family_member(
    0x08,
    "Sensor for temperature, humidity, illumination and CO2" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _illumination(17), _co2(34)],
)
EEP_D2_14_09 = _family_member(
    0x09,
    "Sensor for temperature, humidity, VOC and CO2" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _voc(17), _co2(25)],
)
EEP_D2_14_0A = _family_member(
    0x0A,
    "Sensor for temperature, humidity, illumination, VOC and CO2" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _illumination(17), _voc(34), _co2(42)],
)
EEP_D2_14_0B = _family_member(
    0x0B,
    "Sensor for temperature, humidity and TVOC" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _tvoc(17)],
)
EEP_D2_14_0C = _family_member(
    0x0C, "Sensor for CO2 up to 5000 ppm" + _LINE, [_co2(0, high=5000.0)]
)
EEP_D2_14_0D = _family_member(
    0x0D,
    "Sensor for temperature, humidity, VOC and button A" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _voc(17), _button("BA", "A", 25)],
)
EEP_D2_14_0E = _family_member(
    0x0E,
    "Sensor for temperature, humidity, VOC, CO2 and button A" + _LINE,
    [
        _temperature_9_bits(0),
        _humidity(9),
        _voc(17),
        _co2(25),
        _button("BA", "A", 33),
    ],
)
EEP_D2_14_0F = _family_member(
    0x0F,
    "Sensor for temperature, humidity and barometric pressure" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _barometer(17)],
)
EEP_D2_14_10 = _family_member(
    0x10,
    "Sensor for temperature, humidity, VOC and presence" + _LINE,
    [_temperature_9_bits(0), _humidity(9), _voc(17), _presence(25)],
)
EEP_D2_14_1A = _family_member(
    0x1A,
    "Sensor for temperature, humidity and energy storage",
    [_temperature_9_bits(0), _humidity(9), _energy_storage(17)],
)
EEP_D2_14_1B = _family_member(
    0x1B,
    "Sensor for temperature, humidity, illumination and energy storage",
    [_temperature_9_bits(0), _humidity(9), _illumination(17), _energy_storage(34)],
)
EEP_D2_14_1C = _family_member(
    0x1C,
    "Sensor for temperature, humidity, energy storage and barometric pressure",
    [_temperature_9_bits(0), _humidity(9), _energy_storage(17), _barometer(19)],
)
EEP_D2_14_1D = _family_member(
    0x1D,
    "Sensor for temperature, humidity, illumination, energy storage and barometric pressure",
    [
        _temperature_9_bits(0),
        _humidity(9),
        _illumination(17),
        _energy_storage(34),
        _barometer(36),
    ],
)
EEP_D2_14_20 = _family_member(
    0x20,
    "Outdoor sensor for temperature, humidity, illumination and energy storage",
    [
        _temperature_9_bits(0, *_OUTDOOR),
        _humidity(9),
        _illumination(17),
        _energy_storage(34),
    ],
)
EEP_D2_14_21 = _family_member(
    0x21,
    "Outdoor sensor for temperature and energy storage",
    [_temperature_9_bits(0, *_OUTDOOR), _energy_storage(9)],
)
EEP_D2_14_22 = _family_member(
    0x22,
    "Outdoor sensor for temperature, humidity and energy storage",
    [_temperature_9_bits(0, *_OUTDOOR), _humidity(9), _energy_storage(17)],
)
EEP_D2_14_23 = _family_member(
    0x23,
    "Outdoor sensor for temperature, illumination and energy storage",
    [_temperature_9_bits(0, *_OUTDOOR), _illumination(9), _energy_storage(26)],
)
EEP_D2_14_24 = _family_member(
    0x24,
    "Outdoor sensor for illumination and energy storage",
    [_illumination(0), _energy_storage(17)],
)

# ---------------------------------------------------------------------------
# D2-14-30: smoke detector (submitter: Nexelec). A reserved value or the error value of a field
# gives no value.
#
# Decoded, but without an observable:
# - the conditions of the smoke alarm (maintenance, humidity, temperature): they only say what may
#   have contributed to an alarm, and the profile warns against taking it for a false alarm then;
# - the time since the last maintenance;
# - the comfort index and the air analysis, which rate the temperature and humidity reported here;
# - the energy storage status, as for the family above.
# ---------------------------------------------------------------------------


def _alarm_condition(id: str, name: str, offset: int) -> EEPDataField:
    return EEPDataField(
        id=id,
        name=f"Smoke alarm condition: {name}",
        offset=offset,
        size=1,
        range_enum={0: "OK", 1: "Not OK"},
    )


EEP_D2_14_30 = SimpleProfileSpecification(
    eep=EEP("D2-14-30"),
    name="Smoke detector with temperature, humidity and air analysis",
    datafields=[
        # the profile calls all fields of the smoke alarm SMA
        EEPDataField(
            id="SMA",
            name="Smoke alarm",
            offset=0,
            size=1,
            range_enum={0: "No smoke alarm", 1: "Smoke alarm"},
            observable=Observable.SMOKE_DETECTED,
            true_values=frozenset({1}),
        ),
        EEPDataField(
            id="SMA_FAULT",
            name="Smoke sensor fault",
            offset=1,
            size=1,
            range_enum={0: "No fault", 1: "Fault"},
            observable=Observable.ERROR_LEVEL,
            true_values=frozenset({1}),
        ),
        _alarm_condition("SMA_MAINT", "maintenance", 2),
        _alarm_condition("SMA_HUM", "humidity", 3),
        _alarm_condition("SMA_TMP", "temperature", 4),
        EEPDataField(
            id="SMA_TIME",
            name="Time since the last maintenance",
            offset=5,
            size=8,
            range_min=0,
            range_max=250,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 250.0,
            unit_fn=lambda _: "w",
        ),
        _energy_storage(13),
        EEPDataField(
            id="RPLT",
            name="Remaining product life time",
            offset=15,
            size=8,
            range_min=0,
            range_max=120,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 120.0,
            unit_fn=lambda _: "m",
            observable=Observable.REMAINING_LIFETIME,
        ),
        _byte_scaled("TMP", "Temperature", 23, 50.0, "°C", Observable.TEMPERATURE),
        _humidity(31),
        EEPDataField(
            id="HCI",
            name="Hygrothermal comfort index",
            offset=39,
            size=2,
            range_enum={0: "Good", 1: "Medium", 2: "Bad", 3: "Error"},
        ),
        EEPDataField(
            id="IAQTH",
            name="Air analysis by temperature and humidity",
            offset=41,
            size=3,
            range_enum={
                0: "Optimal",
                1: "Dry",
                2: "High humidity",
                3: "High temperature and humidity",
                4: "Outside the range of the analysis",
                7: "Error",
            },
        ),
    ],
    entities=_entities(
        Observable.SMOKE_DETECTED,
        Observable.ERROR_LEVEL,
        Observable.TEMPERATURE,
        Observable.HUMIDITY,
        Observable.REMAINING_LIFETIME,
    ),
)

# ---------------------------------------------------------------------------
# D2-14-53 and D2-14-54: leak detectors (submitter: Echoflex Solutions). A leak sensor error
# gives no value of water_detected. The past leak detection (a leak since the field was reset
# on the device) has no observable.
# ---------------------------------------------------------------------------

_LEAK_FIELDS = [
    EEPDataField(
        id="LD",
        name="Leak detection",
        offset=0,
        size=2,
        range_enum={0: "No leak detected", 1: "Leak detected", 2: "Leak sensor error"},
        observable=Observable.WATER_DETECTED,
        true_values=frozenset({1}),
        false_values=frozenset({0}),
    ),
    EEPDataField(
        id="PLD",
        name="Past leak detection",
        offset=2,
        size=1,
        range_enum={0: "No leak detected", 1: "Leak detected"},
    ),
]

EEP_D2_14_53 = SimpleProfileSpecification(
    eep=EEP("D2-14-53"),
    name="Leak detector",
    datafields=_LEAK_FIELDS,
    entities=_entities(Observable.WATER_DETECTED),
)

EEP_D2_14_54 = SimpleProfileSpecification(
    eep=EEP("D2-14-54"),
    name="Leak detector with temperature and humidity sensing",
    datafields=[*_LEAK_FIELDS, _temperature_9_bits(3), _humidity(12)],
    entities=_entities(
        Observable.WATER_DETECTED, Observable.TEMPERATURE, Observable.HUMIDITY
    ),
)

__all__ = [
    "EEP_D2_14_00",
    "EEP_D2_14_01",
    "EEP_D2_14_02",
    "EEP_D2_14_03",
    "EEP_D2_14_04",
    "EEP_D2_14_05",
    "EEP_D2_14_06",
    "EEP_D2_14_07",
    "EEP_D2_14_08",
    "EEP_D2_14_09",
    "EEP_D2_14_0A",
    "EEP_D2_14_0B",
    "EEP_D2_14_0C",
    "EEP_D2_14_0D",
    "EEP_D2_14_0E",
    "EEP_D2_14_0F",
    "EEP_D2_14_10",
    "EEP_D2_14_1A",
    "EEP_D2_14_1B",
    "EEP_D2_14_1C",
    "EEP_D2_14_1D",
    "EEP_D2_14_20",
    "EEP_D2_14_21",
    "EEP_D2_14_22",
    "EEP_D2_14_23",
    "EEP_D2_14_24",
    "EEP_D2_14_30",
    "EEP_D2_14_40",
    "EEP_D2_14_41",
    "EEP_D2_14_53",
    "EEP_D2_14_54",
]
