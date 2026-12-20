"""A5-14: Multi-Func Sensor.

A5-14-01: Single input contact (window/door), Supply voltage monitor.
A5-14-02: The same, with Illumination.
A5-14-03: The same as A5-14-01, with Vibration detection.
A5-14-04: The same as A5-14-01, with Vibration detection and Illumination.
A5-14-05: Vibration/Tilt, Supply voltage monitor.
A5-14-06: Vibration/Tilt, Illumination and Supply voltage monitor.
A5-14-07: Dual-door-contact with states open/closed and locked/unlocked, Supply voltage monitor.
A5-14-08: The same, with Vibration detection.
A5-14-09: Window/Door-Sensor with States Open/Closed/Tilt, Supply voltage monitor.
A5-14-0A: The same, with Vibration detection.

Reference: EnOcean Equipment Profiles (EEP), A5-14-01 to A5-14-0A. A5-14-05 is one of the
profiles the EnOcean STM 550 can be set to by NFC. A5-14-09 is used e.g. by
the Eltako FFG7B in its delivery state (Eltako manual FFG7B, 30 000 443 - 2: closed=0x08,
tilted=0x0A, open=0x0E in DB0; supply voltage 0–250 → 0–5 V in DB3). A5-14-0A is used e.g. by
the Eltako mTronic (Eltako's telegram list "Inhalte der Eltako-Funktelegramme": the same DB0
values, DB0.0 = alarm; learn telegram 0x50501680).

Telegram layout (4 data bytes = 32 bits, DB3…DB0):
┌──────┬─────────┬──────┬──────────────────────────────────────────────────────┐
│ Name │  Bits   │  DB  │ Description                                          │
├──────┼─────────┼──────┼──────────────────────────────────────────────────────┤
│ SVC  │  0– 7   │ DB3  │ Supply voltage: 0–250 → 0–5.0 V (valid range)        │
│ ILL  │  8–15   │ DB2  │ A5-14-02/04/06: illumination 0–250 → 0–1000 lx;      │
│      │         │      │ 251 = over range, 252–255 reserved                   │
│ LRNB │    28   │ DB0  │ LRN bit: 0=teach-in telegram, 1=data telegram        │
│ VIB  │    30   │ DB0  │ A5-14-03…06: 0=no vibration, 1=vibration detected    │
│ CT   │    31   │ DB0  │ A5-14-01…04: 0=contact closed, 1=contact open        │
│ DCT  │    29   │ DB0  │ A5-14-07/08: 0=door closed, 1=door open              │
│ LCT  │    30   │ DB0  │ A5-14-07/08: 0=door locked, 1=door unlocked          │
│ VIB  │    31   │ DB0  │ A5-14-08 only: 0=no vibration, 1=vibration detected  │
│ CT   │ 29–30   │ DB0  │ A5-14-09/0A: 0=closed, 1=tilt, 2=reserved, 3=open    │
│ VIB  │    31   │ DB0  │ A5-14-0A only: 0=no vibration, 1=vibration detected  │
└──────┴─────────┴──────┴──────────────────────────────────────────────────────┘
"""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..message import ValueWithContext
from ..profile import EEPDataField, Entity, SimpleProfileSpecification
from ._supply_voltage import SUPPLY_VOLTAGE_MAX, supply_voltage_resolver

_WINDOW_STATES = {0: "closed", 1: "tilted", 3: "open"}


def _resolve_window_state(
    raw: dict, _scaled: dict, _config: dict
) -> ValueWithContext | None:
    """Derive the window state from the contact field; the reserved value gives none."""
    if raw.get("LRNB") == 0:
        return None  # teach-in telegram, ignore
    state = _WINDOW_STATES.get(raw.get("CT", -1))
    if state is None:
        return None
    return ValueWithContext(name="Window state", value=state, unit=None)


_SUPPLY_VOLTAGE = EEPDataField(
    id="SVC",
    name="Supply voltage",
    offset=0,
    size=8,
    range_max=SUPPLY_VOLTAGE_MAX,
    scale_min_fn=lambda _: 0.0,
    scale_max_fn=lambda _: 5.0,
    unit_fn=lambda _: "V",
)
_LRN_BIT = EEPDataField(
    id="LRNB",
    name="LRN bit",
    offset=28,
    size=1,
    range_enum={0: "Teach-in telegram", 1: "Data telegram"},
)


def _vibration(offset: int) -> EEPDataField:
    return EEPDataField(
        id="VIB",
        name="Vibration",
        offset=offset,
        size=1,
        range_enum={0: "No vibration detected", 1: "Vibration detected"},
        observable=Observable.VIBRATION,
        true_values=frozenset({1}),
    )


_DATAFIELDS = [
    _SUPPLY_VOLTAGE,
    _LRN_BIT,
    EEPDataField(
        id="CT",
        name="Contact",
        offset=29,
        size=2,
        range_enum={0: "Closed", 1: "Tilt", 2: "Reserved", 3: "Open"},
    ),
]
_RESOLVERS = {
    Observable.VOLTAGE: supply_voltage_resolver("SVC"),
    Observable.WINDOW_STATE: _resolve_window_state,
}
_OBSERVERS = [
    pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage"),
    pass_through_factory(Observable.WINDOW_STATE),
]
_SUPPLY_VOLTAGE_ENTITY = Entity(
    id="supply_voltage", observables=frozenset({Observable.VOLTAGE})
)
_VIBRATION_ENTITY = Entity(
    id="vibration", observables=frozenset({Observable.VIBRATION})
)
_ENTITIES = [
    _SUPPLY_VOLTAGE_ENTITY,
    Entity(id="window_state", observables=frozenset({Observable.WINDOW_STATE})),
]

_ILLUMINATION = EEPDataField(
    id="ILL",
    name="Illumination",
    offset=8,
    size=8,
    range_max=250,  # 251 = over range, 252...255 reserved
    scale_min_fn=lambda _: 0.0,
    scale_max_fn=lambda _: 1000.0,
    unit_fn=lambda _: "lx",
    observable=Observable.ILLUMINATION,
)
_SINGLE_CONTACT = EEPDataField(
    id="CT",
    name="Contact",
    offset=31,
    size=1,
    range_enum={0: "Contact closed", 1: "Contact open"},
    observable=Observable.CONTACT_STATE,
    true_values=frozenset({1}),
)
_ILLUMINATION_ENTITY = Entity(
    id="illumination", observables=frozenset({Observable.ILLUMINATION})
)
_CONTACT_ENTITY = Entity(
    id="contact_state", observables=frozenset({Observable.CONTACT_STATE})
)


def _multi_func(
    type_: str,
    name: str,
    *,
    illumination: bool = False,
    vibration: bool = False,
    contact: bool = False,
) -> SimpleProfileSpecification:
    """A5-14-01...06: the supply voltage, and each of the other values that the type sends."""
    datafields = [_SUPPLY_VOLTAGE, _LRN_BIT]
    observers = [pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage")]
    entities = [_SUPPLY_VOLTAGE_ENTITY]
    if illumination:
        datafields.append(_ILLUMINATION)
        observers.append(pass_through_factory(Observable.ILLUMINATION))
        entities.append(_ILLUMINATION_ENTITY)
    if vibration:
        datafields.append(_vibration(offset=30))
        observers.append(pass_through_factory(Observable.VIBRATION))
        entities.append(_VIBRATION_ENTITY)
    if contact:
        datafields.append(_SINGLE_CONTACT)
        observers.append(pass_through_factory(Observable.CONTACT_STATE))
        entities.append(_CONTACT_ENTITY)
    return SimpleProfileSpecification(
        eep=EEP(f"A5-14-{type_}"),
        name=name,
        datafields=datafields,
        semantic_resolvers={Observable.VOLTAGE: supply_voltage_resolver("SVC")},
        observers=observers,
        entities=entities,
    )


EEP_A5_14_01 = _multi_func(
    "01", "Single input contact (window/door), supply voltage monitor", contact=True
)
EEP_A5_14_02 = _multi_func(
    "02",
    "Single input contact (window/door), supply voltage monitor and illumination",
    illumination=True,
    contact=True,
)
EEP_A5_14_03 = _multi_func(
    "03",
    "Single input contact (window/door), supply voltage monitor and vibration",
    vibration=True,
    contact=True,
)
EEP_A5_14_04 = _multi_func(
    "04",
    "Single input contact (window/door), supply voltage monitor, vibration and illumination",
    illumination=True,
    vibration=True,
    contact=True,
)

EEP_A5_14_05 = SimpleProfileSpecification(
    eep=EEP("A5-14-05"),
    name="Vibration/tilt sensor, supply voltage monitor",
    datafields=[_SUPPLY_VOLTAGE, _LRN_BIT, _vibration(offset=30)],
    semantic_resolvers={Observable.VOLTAGE: supply_voltage_resolver("SVC")},
    observers=[
        pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage"),
        pass_through_factory(Observable.VIBRATION),
    ],
    entities=[_SUPPLY_VOLTAGE_ENTITY, _VIBRATION_ENTITY],
)

EEP_A5_14_06 = _multi_func(
    "06",
    "Vibration/tilt sensor, illumination and supply voltage monitor",
    illumination=True,
    vibration=True,
)

_DOOR_DATAFIELDS = [
    _SUPPLY_VOLTAGE,
    _LRN_BIT,
    EEPDataField(
        id="DCT",
        name="Door contact",
        offset=29,
        size=1,
        range_enum={0: "Door closed", 1: "Door open"},
        observable=Observable.CONTACT_STATE,
        true_values=frozenset({1}),
    ),
    EEPDataField(
        id="LCT",
        name="Lock contact",
        offset=30,
        size=1,
        range_enum={0: "Door locked", 1: "Door unlocked"},
        observable=Observable.UNLOCKED,
        true_values=frozenset({1}),
    ),
]
_DOOR_OBSERVERS = [
    pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage"),
    pass_through_factory(Observable.CONTACT_STATE),
    pass_through_factory(Observable.UNLOCKED),
]
_DOOR_ENTITIES = [
    _SUPPLY_VOLTAGE_ENTITY,
    Entity(id="contact_state", observables=frozenset({Observable.CONTACT_STATE})),
    Entity(id="unlocked", observables=frozenset({Observable.UNLOCKED})),
]

EEP_A5_14_07 = SimpleProfileSpecification(
    eep=EEP("A5-14-07"),
    name="Dual door contact with states open/closed and locked/unlocked, supply voltage monitor",
    datafields=_DOOR_DATAFIELDS,
    semantic_resolvers={Observable.VOLTAGE: supply_voltage_resolver("SVC")},
    observers=_DOOR_OBSERVERS,
    entities=_DOOR_ENTITIES,
)

EEP_A5_14_08 = SimpleProfileSpecification(
    eep=EEP("A5-14-08"),
    name="Dual door contact with states open/closed and locked/unlocked, supply voltage monitor and vibration detection",
    datafields=[*_DOOR_DATAFIELDS, _vibration(offset=31)],
    semantic_resolvers={Observable.VOLTAGE: supply_voltage_resolver("SVC")},
    observers=[*_DOOR_OBSERVERS, pass_through_factory(Observable.VIBRATION)],
    entities=[*_DOOR_ENTITIES, _VIBRATION_ENTITY],
)

EEP_A5_14_09 = SimpleProfileSpecification(
    eep=EEP("A5-14-09"),
    name="Window/door sensor with states open/closed/tilt, supply voltage monitor",
    datafields=_DATAFIELDS,
    semantic_resolvers=_RESOLVERS,
    observers=_OBSERVERS,
    entities=_ENTITIES,
)

EEP_A5_14_0A = SimpleProfileSpecification(
    eep=EEP("A5-14-0A"),
    name="Window/door sensor with states open/closed/tilt, supply voltage monitor and vibration detection",
    datafields=[*_DATAFIELDS, _vibration(offset=31)],
    semantic_resolvers=_RESOLVERS,
    observers=[*_OBSERVERS, pass_through_factory(Observable.VIBRATION)],
    entities=[*_ENTITIES, _VIBRATION_ENTITY],
)

__all__ = [
    "EEP_A5_14_01",
    "EEP_A5_14_02",
    "EEP_A5_14_03",
    "EEP_A5_14_04",
    "EEP_A5_14_05",
    "EEP_A5_14_06",
    "EEP_A5_14_07",
    "EEP_A5_14_08",
    "EEP_A5_14_09",
    "EEP_A5_14_0A",
]
