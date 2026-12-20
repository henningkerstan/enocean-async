"""D5-00: Contacts and Switches, Single Input Contact"""

from ...protocol.erp1.rorg import RORG
from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..manufacturer import Manufacturer
from ..profile import EEPDataField, EEPTelegram, Entity, SimpleProfileSpecification

_CONTACT = EEPDataField(
    id="CO",
    name="Contact",
    offset=7,
    size=1,
    range_enum={0: "Open", 1: "Closed"},
    observable=Observable.CONTACT_STATE,
    true_values=frozenset({0}),  # open
)

_CONTACT_ENTITY = Entity(
    id=Observable.CONTACT_STATE.value,
    observables=frozenset({Observable.CONTACT_STATE}),
)

EEP_D5_00_01 = SimpleProfileSpecification(
    eep=EEP("D5-00-01"),
    name="Single Input Contact",
    datafields=[_CONTACT],
    observers=[pass_through_factory(Observable.CONTACT_STATE)],
    entities=[_CONTACT_ENTITY],
)


def _voltage(field_id: str, name: str, offset: int) -> EEPDataField:
    return EEPDataField(
        id=field_id,
        name=name,
        offset=offset,
        size=8,
        range_max=255,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 5.0,
        unit_fn=lambda _: "V",
        observable=Observable.VOLTAGE,
    )


# Eltako FFKB and FTKB: besides the contact telegram of D5-00-01, they send their voltages as a
# 4BS telegram from the same ID. The Eltako telegram list gives DB3 the energy storage and DB2
# the battery, each 0..5 V as 0..255.
EEP_D5_00_01_ELTAKO = SimpleProfileSpecification(
    eep=EEP("D5-00-01", Manufacturer.ELTAKO),
    name="Single input contact (Eltako FFKB, FTKB)",
    datafields=[_CONTACT],
    observers=[
        pass_through_factory(Observable.CONTACT_STATE),
        pass_through_factory(
            Observable.VOLTAGE, entity_id="battery_voltage", field_id="BV"
        ),
        pass_through_factory(
            Observable.VOLTAGE, entity_id="energy_storage_voltage", field_id="ESV"
        ),
    ],
    entities=[
        _CONTACT_ENTITY,
        Entity(id="battery_voltage", observables=frozenset({Observable.VOLTAGE})),
        Entity(
            id="energy_storage_voltage", observables=frozenset({Observable.VOLTAGE})
        ),
    ],
    other_rorg_telegrams={
        RORG.RORG_4BS: EEPTelegram(
            name="Voltages",
            datafields=[
                _voltage("ESV", "Energy storage voltage", 0),
                _voltage("BV", "Battery voltage", 8),
            ],
        ),
    },
)
