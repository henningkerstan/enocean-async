"""A5-12-XX: Automated meter reading (AMR) — counter, electricity, gas, water.

A meter sends a reading for each of its measurement channels (A5-12-00, CH) or tariffs (A5-12-01
to 03, TI), 0 to 15; the profile does not say how many a device has. Channel or tariff 0 is
reported on the entities named after the observable (``counter``, ``energy``, …); each other one
is an optional entity that a device gets when it first reports it, numbered from 1 like the
channels of other profiles: raw channel 1 is ``ch2_counter``, raw tariff 1 ``tariff2_energy``.

The current value of A5-12-00 belongs to its channel. The other profiles do not say what the tariff
of a current value means; it is taken as the tariff that is active at the moment, which is how
Eltako's electricity meters send their power, so there is one entity for it (``power``, …).

A5-12-01.ELTAKO: Eltako's electricity meters use the tariff bit for the normal (0) and off-peak
rate (1), as the EEP does: DB0 ``0x09`` / ``0x19`` readings in 0.1 kWh, ``0x0C`` / ``0x1C`` power
in W (Eltako's telegram document, "Inhalte der Eltako-Funktelegramme", T-12). The FSS12 sends the
readings of both rates (Eltako main catalogue 2027). The FWZ12-65A has no tariff input: it sends
the off-peak switchover only when its L input and output are wired the wrong way round, to show
the error (its manual, 30 000 308 - 2), so the off-peak reading stays an entity a device gets when
it first reports it. The telegram document also names a serial-number telegram, DB0 ``0x8F``
(tariff 8, current value, x/1000), every 10 minutes, after the DSZ14(W)DRS of the same group; the
generic profile would report it as a power value. The variant ignores every tariff but 0 and 1, so
it does not matter whether a meter sends it. Being Eltako's variant of A5-12-01, it is also the
profile of an Eltako meter that teaches in (``48 08 0D 80``).

A5-12-01.ELTAKO.FASWZ: the Eltako FASWZ meters in both directions and uses the tariff field for
the direction: tariff 0 is consumption, tariff 1 delivery (DB0 ``0x09`` consumption reading,
``0x19`` reading of delivered energy, ``0x0C`` power; Eltako manual FASWZ-16A, 30 100 015 - 2).
Its delivered energy is the entity ``delivered_energy``, and its power while it delivers
(``0x1C`` by Eltako's telegram document, "Inhalte der Eltako-Funktelegramme", T-12) is reported
as negative. The telegram document also gives it the serial-number telegram of Eltako's meters,
DB0 ``0x8F`` (tariff 8, current value, x/1000): it is no reading, and the variant ignores every
tariff but 0 and 1.
"""

from ...semantics.observable import Observable
from ...semantics.observer_factory import ObserverFactory
from ...semantics.observers.pass_through import EntityByField, pass_through_factory
from ...semantics.types import SemanticResolver
from ..id import EEP
from ..message import ValueWithContext
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

# ---------------------------------------------------------------------------------------------
# Shared by all four types
# ---------------------------------------------------------------------------------------------

_FURTHER_NUMBERS = range(2, 17)
"""The entity numbers of raw channels or tariffs 1 to 15; raw 0 has the plain entity."""


def _compute_mr_scale_max(raw_values: dict[str, int]) -> float:
    """Compute MR scale_max based on DIV field value."""
    div_value = raw_values.get("DIV", 0)
    divisors = [1, 10, 100, 1000]
    divisor = divisors[div_value] if div_value < len(divisors) else 1
    return 16777215.0 / divisor


def _datafields(number_id: str, number_name: str) -> list[EEPDataField]:
    """The fields of all four types; they differ only in the name of the channel/tariff field."""
    return [
        EEPDataField(
            id="MR",
            name="Meter reading",
            offset=0,
            size=24,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=_compute_mr_scale_max,
        ),
        EEPDataField(
            id=number_id,
            name=number_name,
            offset=24,
            size=4,
            scale_min_fn=lambda _: 0.0,
            scale_max_fn=lambda _: 15.0,
            unit_fn=lambda _: "",
        ),
        EEPDataField(
            id="DT",
            name="Data type (unit)",
            offset=29,
            size=1,
            range_enum={
                0: "Cumulative value",
                1: "Current value",
            },
        ),
        EEPDataField(
            id="DIV",
            name="Divisor (scale)",
            offset=30,
            size=2,
            range_enum={
                0: "x/1",
                1: "x/10",
                2: "x/100",
                3: "x/1000",
            },
        ),
    ]


def _cumulative_resolver(unit: str | None) -> SemanticResolver:
    """The cumulative value of a meter, of the channel or tariff the telegram gives."""

    def resolver(
        raw: dict[str, int], scaled: dict[str, ValueWithContext], _config: dict
    ) -> ValueWithContext | None:
        if raw.get("DT") != 0:
            return None
        mr = scaled.get("MR")
        return (
            ValueWithContext(value=mr.value, unit=unit, name="Cumulative value")
            if mr
            else None
        )

    return resolver


def _energy_resolver(
    raw: dict[str, int], scaled: dict[str, ValueWithContext], _config: dict
) -> ValueWithContext | None:
    """The meter reading of an electricity meter, in Wh, of the tariff the telegram gives.

    The profile gives the cumulative value in kWh, with up to three decimals (DIV). In Wh
    this is a whole number; it is computed from the raw values, as the scaled kWh value
    times 1000 is not exact (1234.3 kWh would be 1234300.0000000002 Wh).
    """
    if raw.get("DT") != 0:
        return None
    if "MR" not in raw or "DIV" not in raw:
        return None
    return ValueWithContext(
        value=float(raw["MR"] * 10 ** (3 - raw["DIV"])),
        unit="Wh",
        name="Cumulative value",
    )


def _current_resolver(unit: str | None) -> SemanticResolver:
    """The current value of a meter, of the channel the telegram gives, or of the active tariff."""

    def resolver(
        raw: dict[str, int], scaled: dict[str, ValueWithContext], _config: dict
    ) -> ValueWithContext | None:
        if raw.get("DT") != 1:
            return None
        mr = scaled.get("MR")
        return (
            ValueWithContext(value=mr.value, unit=unit, name="Current value")
            if mr
            else None
        )

    return resolver


def _numbered_id(prefix: str, number: int, observable: Observable) -> str:
    """The entity ID of a further channel or tariff, e.g. ``tariff2_energy``."""
    return f"{prefix}{number}_{observable.value}"


def _numbered_observer(
    observable: Observable, field: str, prefix: str
) -> ObserverFactory:
    """An observer that reports the value on the entity of the channel or tariff it belongs to.

    Raw 0 goes to the entity named after the observable (``energy``), raw n to
    ``{prefix}{n + 1}_{observable}`` (raw tariff 1: ``tariff2_energy``).
    """
    return pass_through_factory(
        observable,
        entity=EntityByField(
            field,
            {0: observable.value}
            | {n - 1: _numbered_id(prefix, n, observable) for n in _FURTHER_NUMBERS},
        ),
    )


def _numbered_entity(prefix: str, number: int, observable: Observable) -> Entity:
    """The entity of a further channel or tariff, e.g. ``tariff2_energy``."""
    return Entity(_numbered_id(prefix, number, observable), frozenset({observable}))


# ---------------------------------------------------------------------------------------------
# A5-12-00: counter with up to 16 channels, each a meter of its own (reading and rate)
# ---------------------------------------------------------------------------------------------

EEP_A5_12_00 = SimpleProfileSpecification(
    eep=EEP("A5-12-00"),
    name="Automated meter reading (AMR), counter",
    datafields=_datafields("CH", "Measurement channel"),
    semantic_resolvers={
        Observable.COUNTER: _cumulative_resolver(None),
        Observable.COUNTER_RATE: _current_resolver("1/s"),
    },
    observers=[
        _numbered_observer(Observable.COUNTER, "CH", "ch"),
        _numbered_observer(Observable.COUNTER_RATE, "CH", "ch"),
    ],
    entities=[
        Entity("counter", frozenset({Observable.COUNTER})),
        Entity("counter_rate", frozenset({Observable.COUNTER_RATE})),
    ],
    optional_entities=[
        _numbered_entity("ch", number, observable)
        for number in _FURTHER_NUMBERS
        for observable in (Observable.COUNTER, Observable.COUNTER_RATE)
    ],
)


# ---------------------------------------------------------------------------------------------
# A5-12-01 to 03: electricity, gas and water meters with up to 16 tariffs
# ---------------------------------------------------------------------------------------------


def _tariff_meter(
    type_: str,
    kind: str,
    reading: Observable,
    reading_resolver: SemanticResolver,
    current: Observable,
    current_resolver: SemanticResolver,
) -> SimpleProfileSpecification:
    """A meter with a reading per tariff, and one current value: that of the active tariff."""
    return SimpleProfileSpecification(
        eep=EEP(f"A5-12-{type_}"),
        name=f"Automated meter reading (AMR), {kind}",
        datafields=_datafields("TI", "Tariff info"),
        semantic_resolvers={reading: reading_resolver, current: current_resolver},
        observers=[
            _numbered_observer(reading, "TI", "tariff"),
            pass_through_factory(current),
        ],
        entities=[
            Entity(reading.value, frozenset({reading})),
            Entity(current.value, frozenset({current})),
        ],
        optional_entities=[
            _numbered_entity("tariff", number, reading) for number in _FURTHER_NUMBERS
        ],
    )


EEP_A5_12_01 = _tariff_meter(
    "01",
    "electricity",
    Observable.ENERGY,
    _energy_resolver,
    Observable.POWER,
    _current_resolver("W"),
)
EEP_A5_12_02 = _tariff_meter(
    "02",
    "gas",
    Observable.GAS_VOLUME,
    _cumulative_resolver("m³"),
    Observable.GAS_FLOW,
    _current_resolver("L/s"),
)
EEP_A5_12_03 = _tariff_meter(
    "03",
    "water",
    Observable.WATER_VOLUME,
    _cumulative_resolver("m³"),
    Observable.WATER_FLOW,
    _current_resolver("L/s"),
)


# ---------------------------------------------------------------------------------------------
# Eltako's electricity meters: tariff 0 or 1 only (DB0 bit 4), any other tariff is no reading
# ---------------------------------------------------------------------------------------------

_ELTAKO_TARIFFS = (0, 1)
"""The tariffs Eltako's meters use; any other, such as 8 for the serial number, is no reading."""


def _eltako_datafields(meanings: dict[int, str], name: str) -> list[EEPDataField]:
    """The fields of A5-12-01, with what tariff 0 and 1 mean to the meter."""
    tariff = EEPDataField(id="TI", name=name, offset=24, size=4, range_enum=meanings)
    return [
        tariff if datafield.id == "TI" else datafield
        for datafield in _datafields("TI", "Tariff info")
    ]


def _eltako_energy_resolver(
    raw: dict[str, int], scaled: dict[str, ValueWithContext], config: dict
) -> ValueWithContext | None:
    """The reading of tariff 0 or 1, in Wh."""
    if raw.get("TI") not in _ELTAKO_TARIFFS:
        return None
    return _energy_resolver(raw, scaled, config)


_power_resolver = _current_resolver("W")


def _eltako_power_resolver(
    raw: dict[str, int], scaled: dict[str, ValueWithContext], config: dict
) -> ValueWithContext | None:
    """The power in W while tariff 0 or 1 is active."""
    if raw.get("TI") not in _ELTAKO_TARIFFS:
        return None
    return _power_resolver(raw, scaled, config)


# ---------------------------------------------------------------------------------------------
# A5-12-01.ELTAKO: Eltako's meters with a normal and an off-peak rate
# ---------------------------------------------------------------------------------------------

EEP_A5_12_01_ELTAKO = SimpleProfileSpecification(
    eep=EEP("A5-12-01.ELTAKO"),
    name="Automated meter reading (AMR), electricity (Eltako)",
    datafields=_eltako_datafields(
        {0: "Normal rate", 1: "Off-peak rate"}, "Rate (tariff info)"
    ),
    semantic_resolvers={
        Observable.ENERGY: _eltako_energy_resolver,
        Observable.POWER: _eltako_power_resolver,
    },
    observers=[
        _numbered_observer(Observable.ENERGY, "TI", "tariff"),
        pass_through_factory(Observable.POWER),
    ],
    entities=[
        Entity("energy", frozenset({Observable.ENERGY})),
        Entity("power", frozenset({Observable.POWER})),
    ],
    # the off-peak reading, under the entity ID the generic profile gives it; optional, as the
    # FWZ12-65A sends it only when wired the wrong way round
    optional_entities=[_numbered_entity("tariff", 2, Observable.ENERGY)],
)


# ---------------------------------------------------------------------------------------------
# A5-12-01.ELTAKO.FASWZ: Eltako's meter in both directions, the direction in the tariff field
# ---------------------------------------------------------------------------------------------


def _faswz_power_resolver(
    raw: dict[str, int], scaled: dict[str, ValueWithContext], config: dict
) -> ValueWithContext | None:
    """The power in W, negative while the meter delivers."""
    power = _eltako_power_resolver(raw, scaled, config)
    if power is None or raw["TI"] == 0:
        return power
    # 0.0 - x, not -x: no delivery is 0 W, not -0 W
    return ValueWithContext(value=0.0 - power.value, unit=power.unit, name=power.name)


EEP_A5_12_01_ELTAKO_FASWZ = SimpleProfileSpecification(
    eep=EEP("A5-12-01.ELTAKO.FASWZ"),
    name="Automated meter reading (AMR), electricity, consumption and delivery (Eltako FASWZ)",
    datafields=_eltako_datafields(
        {0: "Consumption", 1: "Delivery"}, "Direction (tariff info)"
    ),
    semantic_resolvers={
        Observable.ENERGY: _eltako_energy_resolver,
        Observable.POWER: _faswz_power_resolver,
    },
    observers=[
        pass_through_factory(
            Observable.ENERGY,
            entity=EntityByField("TI", {0: "energy", 1: "delivered_energy"}),
        ),
        pass_through_factory(Observable.POWER),
    ],
    entities=[
        Entity("energy", frozenset({Observable.ENERGY})),
        Entity("delivered_energy", frozenset({Observable.ENERGY})),
        Entity("power", frozenset({Observable.POWER})),
    ],
)
