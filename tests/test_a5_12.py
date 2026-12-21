"""Tests for A5-12 (automated meter reading)."""

import asyncio

from fake_esp3 import FakeESP3Module, settle
import pytest

from enocean_async import EEP, EURID, Gateway, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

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


def test_faswz_is_listed_with_a5_12_01():
    device_type = DEVICE_TYPES["ELTAKO/FASWZ-16A"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == EEP("A5-12-01")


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


def test_captured_teach_in_of_a_faswz_names_a5_12_01_of_eltako():
    telegram = ERP1Telegram(
        RORG.RORG_4BS, bytes.fromhex("48080D80"), EURID("05:A1:19:FC")
    )

    assert FourBSTeachInTelegram.from_erp1(telegram).eep == EEP(
        "A5-12-01", Manufacturer.ELTAKO
    )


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


async def test_faswz_does_not_get_the_delivered_energy_as_a_tariff(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(METER, DEVICE_TYPES["ELTAKO/FASWZ-16A"])
    listener = Listener(gateway)

    module.receive(meter_telegram("00000019"))
    await settle()

    assert listener.events == []
    assert "tariff2_energy" not in entity_ids(gateway)
