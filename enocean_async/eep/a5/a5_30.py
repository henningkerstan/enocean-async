"""A5-30-XX: Digital input."""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

_BATTERY_LOW = range(0, 121)
_CONTACT_CLOSED = range(0, 196)
_CONTACT_OPEN = range(196, 256)

_SVC = EEPDataField(
    id="SVC",
    name="Supply voltage",
    offset=8,
    size=8,
    range_enum={
        **{i: "Battery LOW" for i in _BATTERY_LOW},
        **{i: "Battery OK" for i in range(121, 256)},
    },
    observable=Observable.BATTERY_LOW,
    true_values=frozenset(_BATTERY_LOW),
)

_IPS_ENUM = {
    **{i: "Contact closed" for i in _CONTACT_CLOSED},
    **{i: "Contact open" for i in _CONTACT_OPEN},
}

_BATTERY_ENTITY = Entity(
    id=Observable.BATTERY_LOW.value, observables=frozenset({Observable.BATTERY_LOW})
)
_WATER_ENTITY = Entity(
    id=Observable.WATER_DETECTED.value,
    observables=frozenset({Observable.WATER_DETECTED}),
)


def _digital_input(shortcut: str, name: str, offset: int) -> EEPDataField:
    return EEPDataField(
        id=shortcut,
        name=name,
        offset=offset,
        size=1,
        range_enum={0: "Low", 1: "High"},
    )


EEP_A5_30_01 = SimpleProfileSpecification(
    eep=EEP("A5-30-01"),
    name="Single input contact, battery monitor",
    datafields=[
        _SVC,
        EEPDataField(
            id="IPS",
            name="Input state",
            offset=16,
            size=8,
            range_enum=_IPS_ENUM,
            observable=Observable.CONTACT_STATE,
            true_values=frozenset(_CONTACT_OPEN),
        ),
    ],
    observers=[
        pass_through_factory(Observable.BATTERY_LOW),
        pass_through_factory(Observable.CONTACT_STATE),
    ],
    entities=[
        _BATTERY_ENTITY,
        Entity(
            id=Observable.CONTACT_STATE.value,
            observables=frozenset({Observable.CONTACT_STATE}),
        ),
    ],
)

EEP_A5_30_02 = SimpleProfileSpecification(
    eep=EEP("A5-30-02"),
    name="Single input contact",
    datafields=[
        EEPDataField(
            id="IPS",
            name="Input state",
            offset=31,
            size=1,
            range_enum={0: "Contact closed", 1: "Contact open"},
            observable=Observable.CONTACT_STATE,
            true_values=frozenset({1}),
        ),
    ],
    observers=[pass_through_factory(Observable.CONTACT_STATE)],
    entities=[
        Entity(
            id=Observable.CONTACT_STATE.value,
            observables=frozenset({Observable.CONTACT_STATE}),
        ),
    ],
)

# The digital inputs and the wake signal have no observable: what they mean depends on
# the application and is not defined by the profile.
EEP_A5_30_03 = SimpleProfileSpecification(
    eep=EEP("A5-30-03"),
    name="4 digital inputs, wake and temperature",
    datafields=[
        EEPDataField(
            id="TMP",
            name="Temperature",
            offset=8,
            size=8,
            range_min=255,
            range_max=0,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 40.0,
            unit_fn=lambda _: "°C",
            observable=Observable.TEMPERATURE,
        ),
        _digital_input("WA0", "Status of wake", 19),
        _digital_input("DI3", "Digital input 3", 20),
        _digital_input("DI2", "Digital input 2", 21),
        _digital_input("DI1", "Digital input 1", 22),
        _digital_input("DI0", "Digital input 0", 23),
    ],
    observers=[pass_through_factory(Observable.TEMPERATURE)],
    entities=[
        Entity(id="temperature", observables=frozenset({Observable.TEMPERATURE}))
    ],
)

# Eltako FSM60B: a transmitter module for the conductive water probe FWS60. A jumper selects
# what it sends: A5-30-03 (factory setting) or A5-30-01, which also carries the battery state.
# The A5-30-03 variant reads the water state of either setting: the two values of A5-30-01
# differ in the wake bit as well.

# The EEP specification names this application: "water sensor conductive – Wake Status = 0
# (water detected)". The Eltako telegram list gives DB1 = 0x0F / 0x1F, which differ in the
# wake bit only. A device sends 0x0F with the probe in water and 0x1F with a dry one.
EEP_A5_30_03_ELTAKO_FSM60B = SimpleProfileSpecification(
    eep=EEP("A5-30-03.ELTAKO.FSM60B"),
    name="Water sensor (Eltako FSM60B with FWS60, factory setting)",
    datafields=[
        EEPDataField(
            id="WA0",
            name="Status of wake",
            offset=19,
            size=1,
            range_enum={0: "Water detected", 1: "No water"},
            observable=Observable.WATER_DETECTED,
            true_values=frozenset({0}),
        ),
    ],
    observers=[pass_through_factory(Observable.WATER_DETECTED)],
    entities=[_WATER_ENTITY],
)

# The Eltako telegram list gives DB1 = 0x00 / 0xFF and does not say which one means water.
# A device sends 0x00 with the probe in water and 0xFF with a dry one, so "contact closed"
# is water.
EEP_A5_30_01_ELTAKO_FSM60B = SimpleProfileSpecification(
    eep=EEP("A5-30-01.ELTAKO.FSM60B"),
    name="Water sensor, battery monitor (Eltako FSM60B with FWS60, jumper set to A5-30-01)",
    datafields=[
        _SVC,
        EEPDataField(
            id="IPS",
            name="Input state",
            offset=16,
            size=8,
            range_enum=_IPS_ENUM,
            observable=Observable.WATER_DETECTED,
            true_values=frozenset(_CONTACT_CLOSED),
        ),
    ],
    observers=[
        pass_through_factory(Observable.BATTERY_LOW),
        pass_through_factory(Observable.WATER_DETECTED),
    ],
    entities=[_BATTERY_ENTITY, _WATER_ENTITY],
)

# Like A5-30-03, the profile leaves the meaning of the inputs to the application.
EEP_A5_30_04 = SimpleProfileSpecification(
    eep=EEP("A5-30-04"),
    name="3 digital inputs, 1 digital input 8 bits",
    datafields=[
        EEPDataField(
            id="DV0",
            name="Digital value-input",
            offset=16,
            size=8,
            range_min=0,
            range_max=255,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 255.0,
        ),
        _digital_input("DI2", "Digital input 2", 29),
        _digital_input("DI1", "Digital input 1", 30),
        _digital_input("DI0", "Digital input 0", 31),
    ],
    observers=[],
    entities=[],
)

# Despite its name, the profile has no field for the state of the input: a telegram with the
# signal type "normal" reports that the input triggered, a heartbeat that the device is alive.
EEP_A5_30_05 = SimpleProfileSpecification(
    eep=EEP("A5-30-05"),
    name="Single input contact, retransmission, battery monitor",
    datafields=[
        EEPDataField(
            id="VDD",
            name="Supply voltage",
            offset=8,
            size=8,
            range_min=0,
            range_max=255,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 3.3,
            unit_fn=lambda _: "V",
            observable=Observable.VOLTAGE,
        ),
        EEPDataField(
            id="ST",
            name="Signal type",
            offset=16,
            size=1,
            range_enum={0: "Normal signal", 1: "Heartbeat signal"},
        ),
        EEPDataField(
            id="IOS",
            name="Index of signals",
            offset=17,
            size=7,
            range_min=0,
            range_max=127,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 127.0,
        ),
    ],
    observers=[pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage")],
    entities=[Entity(id="supply_voltage", observables=frozenset({Observable.VOLTAGE}))],
)

# The profile gives no shortcuts; IPS follows A5-30-01/02.
EEP_A5_30_06 = SimpleProfileSpecification(
    eep=EEP("A5-30-06"),
    name="Single alternate input contact, retransmission, heartbeat",
    datafields=[
        EEPDataField(
            id="IPS",
            name="Contact",
            offset=16,
            size=1,
            range_enum={0: "Open", 1: "Close"},
            observable=Observable.CONTACT_STATE,
            true_values=frozenset({0}),
        ),
        EEPDataField(
            id="IDX",
            name="Index",
            offset=17,
            size=3,
            range_min=0,
            range_max=7,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 7.0,
        ),
        EEPDataField(
            id="TYP",
            name="Type",
            offset=20,
            size=1,
            range_enum={0: "Trigger event", 1: "Heartbeat"},
        ),
        EEPDataField(
            id="RT",
            name="Retransmission",
            offset=21,
            size=3,
            range_min=0,
            range_max=7,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 7.0,
        ),
    ],
    observers=[pass_through_factory(Observable.CONTACT_STATE)],
    entities=[
        Entity(
            id=Observable.CONTACT_STATE.value,
            observables=frozenset({Observable.CONTACT_STATE}),
        ),
    ],
)
