"""F6-04-01: Key card activated switch."""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

# Inserting the card sends 0x70 as an N-message (NU = 1), taking it out 0x00 as a
# U-message (NU = 0); any other data byte gives no value.
EEP_F6_04_01 = SimpleProfileSpecification(
    eep=EEP("F6-04-01"),
    name="Key card activated switch",
    datafields=[
        EEPDataField(
            id="KC",
            name="Key card",
            offset=0,
            size=8,
            range_enum={0x70: "Inserted", 0x00: "Taken out"},
            observable=Observable.KEY_CARD_INSERTED,
            true_values=frozenset({0x70}),
            false_values=frozenset({0x00}),
        ),
    ],
    observers=[pass_through_factory(Observable.KEY_CARD_INSERTED)],
    entities=[
        Entity(
            id=Observable.KEY_CARD_INSERTED.value,
            observables=frozenset({Observable.KEY_CARD_INSERTED}),
        ),
    ],
)
