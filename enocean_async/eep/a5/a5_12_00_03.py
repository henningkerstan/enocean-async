"""A5-12-XX: Automated meter reading (AMR) — counter, electricity, gas, water."""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ...semantics.types import SemanticResolver
from ..id import EEP
from ..message import ValueWithContext
from ..profile import EEPDataField, Entity, SimpleProfileSpecification


def _compute_mr_scale_max(raw_values: dict[str, int]) -> float:
    """Compute MR scale_max based on DIV field value."""
    div_value = raw_values.get("DIV", 0)
    divisors = [1, 10, 100, 1000]
    divisor = divisors[div_value] if div_value < len(divisors) else 1
    return 16777215.0 / divisor


def _cumulative_resolver(unit: str | None, info_id: str) -> SemanticResolver:
    """The cumulative value of a meter.

    A meter has a reading for each of its channels (CH) or tariffs (TI); only the one of
    channel or tariff 0 is reported, the others would overwrite it.
    """

    def resolver(
        raw: dict[str, int], scaled: dict[str, ValueWithContext], _config: dict
    ) -> ValueWithContext | None:
        if raw.get("DT") != 0 or raw.get(info_id) != 0:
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
    """The meter reading of an electricity meter, in Wh.

    The profile gives the cumulative value in kWh, with up to three decimals (DIV). In Wh
    this is a whole number; it is computed from the raw values, as the scaled kWh value
    times 1000 is not exact (1234.3 kWh would be 1234300.0000000002 Wh). A meter with
    several tariffs has a reading for each of them (TI); only the one of tariff 0 is the
    energy of the meter, the others would overwrite it.
    """
    if raw.get("DT") != 0 or raw.get("TI") != 0:
        return None
    if "MR" not in raw or "DIV" not in raw:
        return None
    return ValueWithContext(
        value=float(raw["MR"] * 10 ** (3 - raw["DIV"])),
        unit="Wh",
        name="Cumulative value",
    )


def _current_resolver(
    unit: str | None, channel_id: str | None = None
) -> SemanticResolver:
    """The current value of a meter.

    The profiles do not say what the tariff of a current value means. It is taken as
    the tariff that is active at the moment, which is how Eltako's electricity meters
    send their power, so the value is reported for every tariff. A channel (channel_id)
    is a meter of its own: only channel 0 is reported.
    """

    def resolver(
        raw: dict[str, int], scaled: dict[str, ValueWithContext], _config: dict
    ) -> ValueWithContext | None:
        if raw.get("DT") != 1:
            return None
        if channel_id is not None and raw.get(channel_id) != 0:
            return None
        mr = scaled.get("MR")
        return (
            ValueWithContext(value=mr.value, unit=unit, name="Current value")
            if mr
            else None
        )

    return resolver


_AMR_CONFIGS = {
    0x00: (
        {
            Observable.COUNTER: _cumulative_resolver(None, "CH"),
            Observable.COUNTER_RATE: _current_resolver("1/s", "CH"),
        },
        [
            pass_through_factory(Observable.COUNTER),
            pass_through_factory(Observable.COUNTER_RATE),
        ],
        [
            Entity("counter", frozenset({Observable.COUNTER})),
            Entity("counter_rate", frozenset({Observable.COUNTER_RATE})),
        ],
    ),
    0x01: (
        {
            Observable.ENERGY: _energy_resolver,
            Observable.POWER: _current_resolver("W"),
        },
        [
            pass_through_factory(Observable.ENERGY),
            pass_through_factory(Observable.POWER),
        ],
        [
            Entity("energy", frozenset({Observable.ENERGY})),
            Entity("power", frozenset({Observable.POWER})),
        ],
    ),
    0x02: (
        {
            Observable.GAS_VOLUME: _cumulative_resolver("m³", "TI"),
            Observable.GAS_FLOW: _current_resolver("L/s"),
        },
        [
            pass_through_factory(Observable.GAS_VOLUME),
            pass_through_factory(Observable.GAS_FLOW),
        ],
        [
            Entity("gas_volume", frozenset({Observable.GAS_VOLUME})),
            Entity("gas_flow", frozenset({Observable.GAS_FLOW})),
        ],
    ),
    0x03: (
        {
            Observable.WATER_VOLUME: _cumulative_resolver("m³", "TI"),
            Observable.WATER_FLOW: _current_resolver("L/s"),
        },
        [
            pass_through_factory(Observable.WATER_VOLUME),
            pass_through_factory(Observable.WATER_FLOW),
        ],
        [
            Entity("water_volume", frozenset({Observable.WATER_VOLUME})),
            Entity("water_flow", frozenset({Observable.WATER_FLOW})),
        ],
    ),
}

_AMR_NAMES = {0x00: "counter", 0x01: "electricity", 0x02: "gas", 0x03: "water"}


class _EEP_A5_12_00_03(SimpleProfileSpecification):
    def __init__(self, _type: int, info_id: str, info_name: str) -> None:
        resolvers, observers, entities = _AMR_CONFIGS[_type]

        super().__init__(
            eep=EEP(f"A5-12-{_type:02X}"),
            name=f"Automated meter reading (AMR), {_AMR_NAMES[_type]}",
            datafields=[
                EEPDataField(
                    id="MR",
                    name="Meter reading",
                    offset=0,
                    size=24,
                    scale_min_fn=lambda _: 0.0,
                    scale_max_fn=_compute_mr_scale_max,
                ),
                EEPDataField(
                    id=info_id,
                    name=info_name,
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
            ],
            semantic_resolvers=resolvers,
            observers=observers,
            entities=entities,
        )


EEP_A5_12_00 = _EEP_A5_12_00_03(
    _type=0x00, info_id="CH", info_name="Measurement channel"
)
EEP_A5_12_01 = _EEP_A5_12_00_03(_type=0x01, info_id="TI", info_name="Tariff info")
EEP_A5_12_02 = _EEP_A5_12_00_03(_type=0x02, info_id="TI", info_name="Tariff info")
EEP_A5_12_03 = _EEP_A5_12_00_03(_type=0x03, info_id="TI", info_name="Tariff info")
