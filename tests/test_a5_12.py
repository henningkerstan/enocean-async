"""Tests for A5-12 (automated meter reading)."""

import asyncio
import math

from fake_esp3 import FakeESP3Module, settle
import pytest

from enocean_async import EEP, EURID, Gateway, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.observers.pass_through import pass_through_factory

SENDER = EURID("01:02:03:04")


def decode(eep: str, data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)
    return {
        observable: (value.value, value.unit)
        for observable, value in message.values.items()
    }


@pytest.mark.parametrize(
    ("data", "energy"),
    [
        pytest.param("00303908", 12_345_000.0, id="divisor_1"),
        pytest.param("00303909", 1_234_500.0, id="divisor_10"),
        pytest.param("00303709", 1_234_300.0, id="divisor_10_exact_in_wh"),
        pytest.param("0030390A", 123_450.0, id="divisor_100"),
        pytest.param("0030390B", 12_345.0, id="divisor_1000"),
        pytest.param("00000009", 0.0, id="nothing_counted_yet"),
    ],
)
def test_a5_12_01_cumulative_value_is_in_kwh(data: str, energy: float):
    """The profile gives the meter reading in kWh; the observable is in Wh, exactly."""
    values = decode("A5-12-01", data)

    assert values == {Observable.ENERGY: (energy, "Wh")}


@pytest.mark.parametrize(
    ("data", "power"),
    [
        pytest.param("0000640C", 100.0, id="tariff_0"),
        pytest.param("0000641C", 100.0, id="while_tariff_1_is_active"),
        pytest.param("0030390D", 1234.5, id="divisor_10"),
    ],
)
def test_a5_12_01_current_value(data: str, power: float):
    values = decode("A5-12-01", data)

    assert values == {Observable.POWER: (pytest.approx(power), "W")}


@pytest.mark.parametrize(
    ("eep", "data", "expected"),
    [
        pytest.param(
            "A5-12-00",
            "00303909",
            {Observable.COUNTER: (pytest.approx(1234.5), None)},
            id="counter",
        ),
        pytest.param(
            "A5-12-00",
            "0030390D",
            {Observable.COUNTER_RATE: (pytest.approx(1234.5), "1/s")},
            id="counter_rate",
        ),
        pytest.param(
            "A5-12-02",
            "00303909",
            {Observable.GAS_VOLUME: (pytest.approx(1234.5), "m³")},
            id="gas_volume",
        ),
        pytest.param(
            "A5-12-02",
            "0030390D",
            {Observable.GAS_FLOW: (pytest.approx(1234.5), "L/s")},
            id="gas_flow",
        ),
        pytest.param(
            "A5-12-03",
            "00303909",
            {Observable.WATER_VOLUME: (pytest.approx(1234.5), "m³")},
            id="water_volume",
        ),
        pytest.param(
            "A5-12-03",
            "0030390D",
            {Observable.WATER_FLOW: (pytest.approx(1234.5), "L/s")},
            id="water_flow",
        ),
    ],
)
def test_other_meters_report_their_values_as_the_profile_gives_them(
    eep: str, data: str, expected: dict
):
    assert decode(eep, data) == expected


# --- channels and tariffs: an entity of its own each ---------------------------------------


async def observe(eep: str, data: str) -> dict[str, tuple[Observable, object]]:
    """The observations of the profile's observers, by entity."""
    spec = EEP_SPECIFICATIONS[EEP(eep)]
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(spec).decode(telegram)
    observations: list[Observation] = []
    for factory in spec.observers:
        factory(SENDER, observations.append).decode(message)
    await asyncio.sleep(0)  # observers emit on the event loop
    return {o.entity: next(iter(o.values.items())) for o in observations}


@pytest.mark.parametrize(
    ("eep", "data", "entity", "observable"),
    [
        pytest.param(
            "A5-12-00", "00006409", "counter", Observable.COUNTER, id="counter_ch0"
        ),
        pytest.param(
            "A5-12-00", "00006419", "ch2_counter", Observable.COUNTER, id="counter_ch1"
        ),
        pytest.param(
            "A5-12-00",
            "000064F9",
            "ch16_counter",
            Observable.COUNTER,
            id="counter_ch15",
        ),
        pytest.param(
            "A5-12-00",
            "0000641D",
            "ch2_counter_rate",
            Observable.COUNTER_RATE,
            id="counter_rate_ch1",
        ),
        pytest.param(
            "A5-12-01", "00006419", "tariff2_energy", Observable.ENERGY, id="energy_t1"
        ),
        pytest.param(
            "A5-12-01",
            "000064F9",
            "tariff16_energy",
            Observable.ENERGY,
            id="energy_t15",
        ),
        pytest.param(
            "A5-12-02",
            "00006419",
            "tariff2_gas_volume",
            Observable.GAS_VOLUME,
            id="gas_volume_t1",
        ),
        pytest.param(
            "A5-12-03",
            "000064F9",
            "tariff16_water_volume",
            Observable.WATER_VOLUME,
            id="water_volume_t15",
        ),
    ],
)
async def test_each_channel_or_tariff_has_its_entity(
    eep: str, data: str, entity: str, observable: Observable
):
    observations = await observe(eep, data)

    assert list(observations) == [entity]
    assert observations[entity][0] is observable
    spec = EEP_SPECIFICATIONS[EEP(eep)]
    assert entity in {e.id for e in [*spec.entities, *spec.optional_entities]}


async def test_current_value_of_a_tariff_is_the_one_entity():
    """The current value is of the active tariff: one entity, whatever the tariff."""
    assert await observe("A5-12-01", "0000641C") == {
        "power": (Observable.POWER, pytest.approx(100.0))
    }


@pytest.mark.parametrize(
    ("data", "entity"),
    [
        pytest.param("00006409", "energy", id="not_applicable_keeps_its_entity"),
        pytest.param("00006419", "delivered_energy", id="named"),
        pytest.param("00006429", "tariff3_energy", id="numbered"),
    ],
)
async def test_named_values_of_the_entity_field_take_precedence_over_numbering(
    data: str, entity: str
):
    """A name for the not-applicable value does not apply: that value keeps entity_id."""
    message = EEPHandler(EEP_SPECIFICATIONS[EEP("A5-12-01")]).decode(
        ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    )
    observations: list[Observation] = []
    observer = pass_through_factory(
        Observable.ENERGY,
        entity_id_field="TI",
        entity_id_not_applicable=0,
        entity_id_prefix="tariff",
        entity_id_offset=1,
        entity_id_suffix="_energy",
        entity_id_names={0: "ignored", 1: "delivered_energy"},
    )(SENDER, observations.append)

    observer.decode(message)
    await asyncio.sleep(0)  # observers emit on the event loop

    assert [o.entity for o in observations] == [entity]


def test_optional_entities_are_channels_or_tariffs_1_to_15():
    ids = {
        eep: [e.id for e in EEP_SPECIFICATIONS[EEP(eep)].optional_entities]
        for eep in ("A5-12-00", "A5-12-01", "A5-12-02", "A5-12-03")
    }

    assert len(ids["A5-12-00"]) == 30
    assert ids["A5-12-00"][:2] == ["ch2_counter", "ch2_counter_rate"]
    assert ids["A5-12-00"][-1] == "ch16_counter_rate"
    assert ids["A5-12-01"] == [f"tariff{n}_energy" for n in range(2, 17)]
    assert ids["A5-12-02"][0] == "tariff2_gas_volume"
    assert ids["A5-12-03"][-1] == "tariff16_water_volume"


@pytest.mark.parametrize(
    ("eep", "expected"),
    [
        pytest.param(
            "A5-12-02",
            {Observable.GAS_FLOW: (pytest.approx(100.0), "L/s")},
            id="gas_flow",
        ),
        pytest.param(
            "A5-12-03",
            {Observable.WATER_FLOW: (pytest.approx(100.0), "L/s")},
            id="water_flow",
        ),
    ],
)
def test_current_value_is_reported_while_another_tariff_is_active(
    eep: str, expected: dict
):
    assert decode(eep, "0000641C") == expected


# --- Eltako FASWZ-16A, captured from a device ----------------------------------------------

# An FASWZ-16A sends its consumption reading (DB0 0x09), its reading of delivered energy
# (0x19, as its manual names it; the tariff bit marks the direction) and its power (0x0C).


def test_faswz_is_listed_with_its_eltako_variant():
    device_type = DEVICE_TYPES["ELTAKO/FASWZ-16A"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == EEP("A5-12-01.ELTAKO.FASWZ")


@pytest.mark.parametrize(
    ("data", "values"),
    [
        pytest.param(
            "00000109", {Observable.ENERGY: (100.0, "Wh")}, id="consumption_0.1_kwh"
        ),
        pytest.param(
            "00000209", {Observable.ENERGY: (200.0, "Wh")}, id="consumption_0.2_kwh"
        ),
        pytest.param("0004E50C", {Observable.POWER: (1253.0, "W")}, id="power_1253_w"),
        pytest.param("0000000C", {Observable.POWER: (0.0, "W")}, id="power_0_w"),
        # its tariff bit gives the direction: the reading of delivered energy is tariff 1
        pytest.param("00000019", {Observable.ENERGY: (0.0, "Wh")}, id="delivery"),
    ],
)
def test_captured_telegrams_of_a_faswz(data: str, values: dict):
    profile = str(DEVICE_TYPES["ELTAKO/FASWZ-16A"].eep)

    assert decode(profile, data) == values


@pytest.mark.parametrize(
    ("data", "entity", "observable", "value"),
    [
        pytest.param("00000209", "energy", Observable.ENERGY, 200.0, id="consumption"),
        pytest.param(
            "00000019", "delivered_energy", Observable.ENERGY, 0.0, id="delivery"
        ),
        pytest.param("0004E50C", "power", Observable.POWER, 1253.0, id="power"),
    ],
)
async def test_captured_telegrams_of_a_faswz_by_entity(
    data: str, entity: str, observable: Observable, value: float
):
    profile = str(DEVICE_TYPES["ELTAKO/FASWZ-16A"].eep)

    observations = await observe(profile, data)

    assert observations == {entity: (observable, value)}


# Not captured: the FASWZ delivered nothing during the capture, and in about 38 minutes of it
# (four full sets) it sent no serial-number telegram. Eltako's telegram document ("Inhalte der
# Eltako-Funktelegramme", T-12) gives its power while it delivers as DB0 0x1C, and a
# serial-number telegram as for Eltako's bus meters: DB0 0x8F, with DB1 0x00 or 0x01.


async def test_faswz_reports_a_delivered_reading_in_wh():
    observations = await observe("A5-12-01.ELTAKO.FASWZ", "00006419")

    assert observations == {"delivered_energy": (Observable.ENERGY, 10_000.0)}


@pytest.mark.parametrize(
    ("data", "power"),
    [
        pytest.param("0000641C", -100.0, id="delivers_100_w"),
        pytest.param("0004E51C", -1253.0, id="delivers_1253_w"),
        pytest.param("0000001C", 0.0, id="delivers_nothing"),
    ],
)
def test_faswz_power_is_negative_while_it_delivers(data: str, power: float):
    values = decode("A5-12-01.ELTAKO.FASWZ", data)

    assert values == {Observable.POWER: (power, "W")}
    assert math.copysign(1.0, values[Observable.POWER][0]) == math.copysign(1.0, power)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("1200008F", id="serial_number_first_digits"),
        pytest.param("3456018F", id="serial_number_further_digits"),
        pytest.param("00006429", id="another_tariff_reading"),
        pytest.param("0000642C", id="another_tariff_power"),
    ],
)
async def test_faswz_reports_nothing_for_a_telegram_of_another_tariff(data: str):
    assert decode("A5-12-01.ELTAKO.FASWZ", data) == {}
    assert await observe("A5-12-01.ELTAKO.FASWZ", data) == {}


def test_captured_teach_in_of_a_faswz_names_a5_12_01_of_eltako():
    telegram = ERP1Telegram(
        RORG.RORG_4BS, bytes.fromhex("48080D80"), EURID("05:A1:19:FC")
    )

    assert FourBSTeachInTelegram.from_erp1(telegram).eep == EEP(
        "A5-12-01", Manufacturer.ELTAKO
    )


# --- Eltako meters with a normal and an off-peak rate ---------------------------------------

# Eltako's telegram document (T-12): DB0 0x09 / 0x19 readings in 0.1 kWh, 0x0C / 0x1C power in W,
# and, named after the DSZ14(W)DRS of the same group, the serial number S-AABBCC in two telegrams
# with DB0 0x8F (DB1 0x00: AA in DB3; DB1 0x01: BB in DB2, CC in DB3). The FSS12 sends both rates
# (main catalogue 2027); the FWZ12-65A sends the off-peak rate only when wired the wrong way round.


@pytest.mark.parametrize(
    ("data", "entity", "observable", "value"),
    [
        pytest.param(
            "00303909", "energy", Observable.ENERGY, 1_234_500.0, id="normal_rate"
        ),
        pytest.param(
            "00303919",
            "tariff2_energy",
            Observable.ENERGY,
            1_234_500.0,
            id="off_peak_rate",
        ),
        pytest.param("0000640C", "power", Observable.POWER, 100.0, id="power_normal"),
        pytest.param("0000641C", "power", Observable.POWER, 100.0, id="power_off_peak"),
    ],
)
async def test_eltako_meter_reports_its_rates(
    data: str, entity: str, observable: Observable, value: float
):
    observations = await observe(str(DEVICE_TYPES["ELTAKO/FSS12"].eep), data)

    assert observations == {entity: (observable, pytest.approx(value))}


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("1200008F", id="serial_number_first_digits"),
        pytest.param("3456018F", id="serial_number_further_digits"),
        pytest.param("00006429", id="another_tariff_reading"),
        pytest.param("0000642C", id="another_tariff_power"),
    ],
)
async def test_eltako_meter_reports_nothing_for_another_tariff(data: str):
    assert decode("A5-12-01.ELTAKO", data) == {}
    assert await observe("A5-12-01.ELTAKO", data) == {}


# --- the gateway: a channel or tariff is an entity of the device from its first report -------

METER = EURID("01:02:03:05")


class Listener:
    """Collects the entities the gateway adds and the observations of the meter, in order."""

    def __init__(self, gateway: Gateway) -> None:
        self.events: list[tuple] = []
        gateway.add_device_entity_added_callback(
            lambda address, entity, observation: self.events.append(
                ("added", entity.id, observation.entity)
            )
        )
        gateway.add_observation_callback(self.__observed)

    def __observed(self, observation: Observation) -> None:
        # the readings of the meter, not its metadata or the gateway's own observations
        metadata = {"rssi", "last_seen", "telegram_count"}
        if observation.device == METER and observation.entity not in metadata:
            self.events.append(("observed", observation.entity))


def meter_telegram(data: str) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), METER)


def entity_ids(gateway: Gateway) -> set[str]:
    return {entity.id for entity in gateway.device_spec(METER).entities}


async def test_first_report_of_a_channel_adds_its_entity(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(METER, DEVICE_TYPES["EEP/A5-12-00"])
    listener = Listener(gateway)
    assert "ch2_counter" not in entity_ids(gateway)

    module.receive(meter_telegram("00006409"))  # channel 0: an entity it has
    module.receive(meter_telegram("00006419"))  # channel 1: first report
    module.receive(meter_telegram("00006519"))  # channel 1 again
    await settle()

    assert listener.events == [
        ("observed", "counter"),
        ("added", "ch2_counter", "ch2_counter"),
        ("observed", "ch2_counter"),
        ("observed", "ch2_counter"),
    ]
    assert "ch2_counter" in entity_ids(gateway)
    assert "ch3_counter" not in entity_ids(gateway)


async def test_additional_entities_are_there_from_the_start(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(
        METER, DEVICE_TYPES["EEP/A5-12-01"], additional_entities=["tariff2_energy"]
    )
    listener = Listener(gateway)
    assert "tariff2_energy" in entity_ids(gateway)

    module.receive(meter_telegram("00006419"))
    await settle()

    assert listener.events == [("observed", "tariff2_energy")]


async def test_additional_entity_of_another_profile_is_ignored(
    gateway: Gateway, caplog: pytest.LogCaptureFixture
):
    gateway.add_device(
        METER, DEVICE_TYPES["EEP/A5-12-01"], additional_entities=["ch2_counter"]
    )

    assert "ch2_counter" not in entity_ids(gateway)
    assert "ch2_counter" in caplog.text


async def test_faswz_reports_its_delivered_energy_on_an_entity_it_has(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(METER, DEVICE_TYPES["ELTAKO/FASWZ-16A"])
    listener = Listener(gateway)
    assert {"energy", "delivered_energy", "power"} <= entity_ids(gateway)

    module.receive(meter_telegram("00000019"))
    module.receive(meter_telegram("1200008F"))  # serial number
    await settle()

    assert listener.events == [("observed", "delivered_energy")]
    assert "tariff2_energy" not in entity_ids(gateway)


async def test_eltako_meter_gets_its_off_peak_reading_when_it_first_reports_it(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(METER, DEVICE_TYPES["ELTAKO/FWZ12-65A"])
    listener = Listener(gateway)
    assert "tariff2_energy" not in entity_ids(gateway)

    module.receive(meter_telegram("1200008F"))  # serial number: nothing
    module.receive(meter_telegram("00303919"))  # off-peak rate
    await settle()

    assert listener.events == [
        ("added", "tariff2_energy", "tariff2_energy"),
        ("observed", "tariff2_energy"),
    ]


# the teach-in of an Eltako meter at power-up, captured from a FASWZ-16A
ELTAKO_METER_TEACH_IN = "48080D80"


async def test_an_eltako_meter_that_teaches_in_gets_the_eltako_variant(
    learning_gateway: Gateway, module: FakeESP3Module
):
    module.receive(meter_telegram(ELTAKO_METER_TEACH_IN))
    await settle()

    assert learning_gateway.device_spec(METER).device_type.eep == EEP("A5-12-01.ELTAKO")


async def test_a_generic_eltako_meter_that_teaches_in_again_keeps_its_entities(
    learning_gateway: Gateway, module: FakeESP3Module
):
    """Also the off-peak reading it has reported: the variant has it under the same entity ID."""
    learning_gateway.add_device(
        METER, DEVICE_TYPES["EEP/A5-12-01"], additional_entities=["tariff2_energy"]
    )
    before = entity_ids(learning_gateway)

    module.receive(meter_telegram(ELTAKO_METER_TEACH_IN))
    await settle()

    assert learning_gateway.device_spec(METER).device_type.eep == EEP("A5-12-01.ELTAKO")
    assert "tariff2_energy" in before
    assert entity_ids(learning_gateway) == before
