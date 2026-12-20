"""A5-09: Gas Sensor.

A5-09-04: CO2 Sensor, with humidity and temperature.
A5-09-05: VOC Sensor (ppb), with the VOC index; see the section below A5-09-04.
A5-09-0C: VOC Sensor (ppb or μg/m³); see the section below A5-09-04.

Reference: EnOcean Equipment Profiles (EEP), A5-09-04. Used e.g. by the Eltako FCO2TS
(Eltako manual FCO2TS, 30 065 278 - 1: humidity 0–200 → 0–100 % in DB3, CO2 0–255 →
0–2550 ppm in DB2, temperature 0–255 → 0–51 °C in DB1).

Telegram layout (4 data bytes = 32 bits, DB3…DB0):
┌──────┬─────────┬──────┬──────────────────────────────────────────────────────┐
│ Name │  Bits   │  DB  │ Description                                          │
├──────┼─────────┼──────┼──────────────────────────────────────────────────────┤
│ HUM  │  0– 7   │ DB3  │ Rel. humidity: 0–200 → 0–100 %                       │
│ CONC │  8–15   │ DB2  │ CO2 concentration: 0–255 → 0–2550 ppm                │
│ TMP  │ 16–23   │ DB1  │ Temperature: 0–255 → 0–51.0 °C                       │
│ LRNB │    28   │ DB0  │ LRN bit: 0=teach-in telegram, 1=data telegram        │
│ HSN  │    29   │ DB0  │ Humidity sensor: 0=not available, 1=available        │
│ TSN  │    30   │ DB0  │ Temperature sensor: 0=not available, 1=available     │
└──────┴─────────┴──────┴──────────────────────────────────────────────────────┘
"""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ...semantics.types import SemanticResolver
from ..id import EEP
from ..message import ValueWithContext
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

_HUM_MAX = 200
_AVAILABILITY = {0: "Not available", 1: "Available"}


def _resolve_humidity(
    raw: dict, scaled: dict, _config: dict
) -> ValueWithContext | None:
    """Give the humidity only if the device has a humidity sensor."""
    if raw.get("HSN") != 1 or raw.get("HUM", _HUM_MAX + 1) > _HUM_MAX:
        return None
    return scaled.get("HUM")


def _resolve_temperature(
    raw: dict, scaled: dict, _config: dict
) -> ValueWithContext | None:
    """Give the temperature only if the device has a temperature sensor."""
    if raw.get("TSN") != 1:
        return None
    return scaled.get("TMP")


EEP_A5_09_04 = SimpleProfileSpecification(
    eep=EEP("A5-09-04"),
    name="CO2 sensor with humidity and temperature",
    datafields=[
        EEPDataField(
            id="HUM",
            name="Humidity",
            offset=0,
            size=8,
            range_max=_HUM_MAX,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 100.0,
            unit_fn=lambda _: "%",
        ),
        EEPDataField(
            id="CONC",
            name="CO2 concentration",
            offset=8,
            size=8,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 2550.0,
            unit_fn=lambda _: "ppm",
            observable=Observable.CO2,
        ),
        EEPDataField(
            id="TMP",
            name="Temperature",
            offset=16,
            size=8,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 51.0,
            unit_fn=lambda _: "°C",
        ),
        EEPDataField(
            id="LRNB",
            name="LRN bit",
            offset=28,
            size=1,
            range_enum={0: "Teach-in telegram", 1: "Data telegram"},
        ),
        EEPDataField(
            id="HSN",
            name="Humidity sensor",
            offset=29,
            size=1,
            range_enum=_AVAILABILITY,
        ),
        EEPDataField(
            id="TSN",
            name="Temperature sensor",
            offset=30,
            size=1,
            range_enum=_AVAILABILITY,
        ),
    ],
    semantic_resolvers={
        Observable.HUMIDITY: _resolve_humidity,
        Observable.TEMPERATURE: _resolve_temperature,
    },
    observers=[
        pass_through_factory(Observable.CO2),
        pass_through_factory(Observable.HUMIDITY),
        pass_through_factory(Observable.TEMPERATURE),
    ],
    entities=[
        Entity(id="co2", observables=frozenset({Observable.CO2})),
        Entity(id="humidity", observables=frozenset({Observable.HUMIDITY})),
        Entity(id="temperature", observables=frozenset({Observable.TEMPERATURE})),
    ],
)

# ---------------------------------------------------------------------------
# A5-09-05 and A5-09-0C: VOC sensors
#
# ┌────────┬─────────┬──────┬──────────────────────────────────────────────────────┐
# │ Name   │  Bits   │  DB  │ Description                                          │
# ├────────┼─────────┼──────┼──────────────────────────────────────────────────────┤
# │ Conc   │  0–15   │ DB3–2│ VOC concentration 0–65535, times the scale multiplier│
# │ VOC_ID │ 16–23   │ DB1  │ Which VOC: 0 = total VOC, specific gases, …          │
# │ LRNB   │    28   │ DB0  │ LRN bit: 0=teach-in telegram, 1=data telegram        │
# │ UNIT   │    29   │ DB0  │ A5-09-0C only: 0 = ppb, 1 = μg/m³ (A5-09-05: ppb)    │
# │ SCM    │ 30–31   │ DB0  │ Scale multiplier: 0.01, 0.1, 1, 10                   │
# └────────┴─────────┴──────┴──────────────────────────────────────────────────────┘
#
# These profiles report the total VOC (VOC ID 0) and, in A5-09-05, the VOC index (VOC ID 27).
# A specific gas is not reported. Eltako's telegram list: the FLGTF55E sends A5-09-0C with
# total VOC in ppb (DB1 = 0x00, DB0 = 0x0A), the FLT58 A5-09-05 with the VOC index 0..500
# (DB1 = 0x1B, DB0 = 0x0A).
# ---------------------------------------------------------------------------

_TOTAL_VOC = 0
_VOC_INDEX = 27  # A5-09-05 only: in A5-09-0C, 27 is naphthalene

_VOC_NAMES = {
    0: "VOCT (total)",
    1: "Formaldehyde",
    2: "Benzene",
    3: "Styrene",
    4: "Toluene",
    5: "Tetrachloroethylene",
    6: "Xylene",
    7: "n-Hexane",
    8: "n-Octane",
    9: "Cyclopentane",
    10: "Methanol",
    11: "Ethanol",
    12: "1-Pentanol",
    13: "Acetone",
    14: "Ethylene oxide",
    15: "Acetaldehyde",
    16: "Acetic acid",
    17: "Propionic acid",
    18: "Valeric acid",
    19: "Butyric acid",
    20: "Ammoniac",
    22: "Hydrogen sulfide",
    23: "Dimethylsulfide",
    24: "2-Butanol (butyl alcohol)",
    25: "2-Methylpropanol",
    26: "Diethyl ether",
}
_VOC_IDS_A5_09_05 = {**_VOC_NAMES, _VOC_INDEX: "VOC index", 255: "Ozone"}
_VOC_IDS_A5_09_0C = {
    **_VOC_NAMES,
    27: "Naphthalene",
    28: "4-Phenylcyclohexene",
    29: "Limonene",
    30: "Trichloroethylene",
    31: "Isovaleric acid",
    32: "Indole",
    33: "Cadaverine",
    34: "Putrescine",
    35: "Caproic acid",
    255: "Ozone",
}

# scale multiplier 0.01, 0.1, 1, 10 as (multiplier, divisor), so that e.g. 123 × 0.01 is 1.23
_SCALE = {0: (1, 100), 1: (1, 10), 2: (1, 1), 3: (10, 1)}
_PPB = 0
_MICROGRAMS = 1


def _voc_resolver(
    voc_id: int, unit: int, name: str, unit_text: str | None
) -> SemanticResolver:
    """Give the concentration if the telegram is about this VOC in this unit."""

    def resolve(raw: dict, _scaled: dict, _config: dict) -> ValueWithContext | None:
        # A5-09-05 has no unit field: it is always ppb
        if raw.get("VOC_ID") != voc_id or raw.get("UNIT", _PPB) != unit:
            return None
        conc, scm = raw.get("Conc"), raw.get("SCM")
        if conc is None or scm not in _SCALE:
            return None
        multiplier, divisor = _SCALE[scm]
        return ValueWithContext(
            name=name, value=conc * multiplier / divisor, unit=unit_text
        )

    return resolve


def _voc_fields(voc_ids: dict[int, str], *, unit: bool) -> list[EEPDataField]:
    return [
        EEPDataField(id="Conc", name="VOC concentration", offset=0, size=16),
        EEPDataField(
            id="VOC_ID",
            name="VOC identification",
            offset=16,
            size=8,
            range_enum=voc_ids,
        ),
        EEPDataField(
            id="LRNB",
            name="LRN bit",
            offset=28,
            size=1,
            range_enum={0: "Teach-in telegram", 1: "Data telegram"},
        ),
        *(
            [
                EEPDataField(
                    id="UNIT",
                    name="Unit of VOC concentration",
                    offset=29,
                    size=1,
                    range_enum={_PPB: "ppb", _MICROGRAMS: "μg/m³"},
                )
            ]
            if unit
            else []
        ),
        EEPDataField(
            id="SCM",
            name="Scale multiplier",
            offset=30,
            size=2,
            range_enum={0: "0.01", 1: "0.1", 2: "1", 3: "10"},
        ),
    ]


_TVOC_PPB = _voc_resolver(_TOTAL_VOC, _PPB, "Total VOC", "ppb")

EEP_A5_09_05 = SimpleProfileSpecification(
    eep=EEP("A5-09-05"),
    name="VOC sensor",
    datafields=_voc_fields(_VOC_IDS_A5_09_05, unit=False),
    semantic_resolvers={
        Observable.TVOC: _TVOC_PPB,
        Observable.VOC_INDEX: _voc_resolver(_VOC_INDEX, _PPB, "VOC index", None),
    },
    observers=[
        pass_through_factory(Observable.TVOC),
        pass_through_factory(Observable.VOC_INDEX),
    ],
    entities=[
        Entity(id="tvoc", observables=frozenset({Observable.TVOC})),
        Entity(id="voc_index", observables=frozenset({Observable.VOC_INDEX})),
    ],
)

EEP_A5_09_0C = SimpleProfileSpecification(
    eep=EEP("A5-09-0C"),
    name="VOC sensor, ppb or μg/m³",
    datafields=_voc_fields(_VOC_IDS_A5_09_0C, unit=True),
    semantic_resolvers={
        Observable.TVOC: _TVOC_PPB,
        Observable.TVOC_MASS: _voc_resolver(
            _TOTAL_VOC, _MICROGRAMS, "Total VOC", "μg/m³"
        ),
    },
    observers=[
        pass_through_factory(Observable.TVOC),
        pass_through_factory(Observable.TVOC_MASS),
    ],
    entities=[
        Entity(id="tvoc", observables=frozenset({Observable.TVOC})),
        Entity(id="tvoc_mass", observables=frozenset({Observable.TVOC_MASS})),
    ],
)

# ---------------------------------------------------------------------------
# A5-09-08 and A5-09-09: pure CO2 sensors
# ---------------------------------------------------------------------------

_PURE_CO2 = EEPDataField(
    id="CO2",
    name="CO2 measurement",
    offset=16,
    size=8,
    scale_min_fn=lambda _: 0.0,
    scale_max_fn=lambda _: 2000.0,
    unit_fn=lambda _: "ppm",
    observable=Observable.CO2,
)

EEP_A5_09_08 = SimpleProfileSpecification(
    eep=EEP("A5-09-08"),
    name="Pure CO2 sensor",
    datafields=[_PURE_CO2],
    observers=[pass_through_factory(Observable.CO2)],
    entities=[Entity(id="co2", observables=frozenset({Observable.CO2}))],
)

# The power failure detection has no observable: it tells that the device was cut from its
# power source and will stop soon, and that the CO2 value is the last valid one.
EEP_A5_09_09 = SimpleProfileSpecification(
    eep=EEP("A5-09-09"),
    name="Pure CO2 sensor with power failure detection",
    datafields=[
        _PURE_CO2,
        EEPDataField(
            id="PFD",
            name="Power failure detection",
            offset=29,
            size=1,
            range_enum={0: "Power failure not detected", 1: "Power failure detected"},
        ),
    ],
    observers=[pass_through_factory(Observable.CO2)],
    entities=[Entity(id="co2", observables=frozenset({Observable.CO2}))],
)


__all__ = [
    "EEP_A5_09_04",
    "EEP_A5_09_05",
    "EEP_A5_09_08",
    "EEP_A5_09_09",
    "EEP_A5_09_0C",
]
