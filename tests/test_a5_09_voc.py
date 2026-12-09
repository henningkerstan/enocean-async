"""Tests for the VOC sensors A5-09-05 and A5-09-0C."""

from fake_esp3 import FakeESP3Module, install, settle
import pytest

from enocean_async import EEP, EURID, BaseAddress, Gateway, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
A5_09_05 = EEP("A5-09-05")
A5_09_0C = EEP("A5-09-0C")


def telegram(data: str) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)


def decode(eep: EEP, data: str) -> dict:
    message = EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram(data))
    return {o: (v.value, v.unit) for o, v in message.values.items()}


def decode_values(eep: EEP, data: str) -> dict:
    return EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram(data)).values


# --- the Eltako examples of the telegram list ---------------------------------------------


def test_flgtf55e_total_voc_in_ppb():
    # A5-09-0C: DB3+DB2 = TVOC, DB1 = 0x00 (total VOC), DB0 = 0x0A (ppb, multiplier 1)
    assert decode(A5_09_0C, "01F4000A") == {Observable.TVOC: (500.0, "ppb")}


def test_flgtf55e_is_listed_with_a5_09_0c():
    device_type = DEVICE_TYPES["ELTAKO/FLGTF55E"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == A5_09_0C


def test_flt58_voc_index():
    # A5-09-05: DB3+DB2 = 0..500, DB1 = 0x1B (VOC ID 27, the VOC index), DB0 = 0x0A
    assert decode(A5_09_05, "00641B0A") == {Observable.VOC_INDEX: (100.0, None)}


# --- the Eltako FLT58, captured from a device ---------------------------------------------

# An FLT58-am sends from two IDs in the base ID range: A5-09-05 with the VOC index from the
# first, A5-04-02 with temperature and humidity from the next.
FLT58_VOC = BaseAddress("FF:C4:39:00")
FLT58_CLIMATE = BaseAddress("FF:C4:39:01")


def test_flt58_is_listed_with_a5_09_05():
    device_type = DEVICE_TYPES["ELTAKO/FLT58"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == A5_09_05


@pytest.mark.parametrize(
    ("data", "index"),
    [("00611B0A", 97.0), ("00631B0A", 99.0)],
)
def test_captured_voc_index_of_an_flt58(data: str, index: float):
    assert decode(A5_09_05, data) == {Observable.VOC_INDEX: (index, None)}


@pytest.mark.parametrize(
    ("data", "humidity", "temperature"),
    [("006F7D0F", 44.4, 20.0), ("00707E0F", 44.8, 20.32), ("006E7E0F", 44.0, 20.32)],
)
def test_captured_climate_telegram_of_an_flt58(
    data: str, humidity: float, temperature: float
):
    values = {o: v.value for o, v in decode_values(EEP("A5-04-02"), data).items()}

    assert values == {
        Observable.HUMIDITY: pytest.approx(humidity),
        Observable.TEMPERATURE: pytest.approx(temperature),
    }


# --- the profiles -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("db0", "tvoc"),
    [
        pytest.param("08", 1.23, id="times_0.01"),
        pytest.param("09", 12.3, id="times_0.1"),
        pytest.param("0A", 123.0, id="times_1"),
        pytest.param("0B", 1230.0, id="times_10"),
    ],
)
@pytest.mark.parametrize("eep", [A5_09_05, A5_09_0C], ids=["a5_09_05", "a5_09_0c"])
def test_scale_multiplier(eep: EEP, db0: str, tvoc: float):
    assert decode(eep, f"007B00{db0}") == {Observable.TVOC: (tvoc, "ppb")}


@pytest.mark.parametrize("eep", [A5_09_05, A5_09_0C], ids=["a5_09_05", "a5_09_0c"])
def test_largest_value(eep: EEP):
    assert decode(eep, "FFFF000B") == {Observable.TVOC: (655350.0, "ppb")}


@pytest.mark.parametrize(
    ("db0", "tvoc"),
    [
        pytest.param("0C", 1.23, id="times_0.01"),
        pytest.param("0D", 12.3, id="times_0.1"),
        pytest.param("0E", 123.0, id="times_1"),
        pytest.param("0F", 1230.0, id="times_10"),
    ],
)
def test_a5_09_0c_total_voc_by_mass(db0: str, tvoc: float):
    # DB0.2 = 1: µg/m³
    assert decode(A5_09_0C, f"007B00{db0}") == {Observable.TVOC_MASS: (tvoc, "µg/m³")}


def test_a5_09_05_has_no_unit_bit():
    # DB0.2 is not used in A5-09-05: the value stays in ppb
    assert decode(A5_09_05, "01F4000E") == {Observable.TVOC: (500.0, "ppb")}


def test_voc_index_with_scale_multiplier():
    assert decode(A5_09_05, "03E81B09") == {Observable.VOC_INDEX: (100.0, None)}


@pytest.mark.parametrize(
    ("eep", "data"),
    [
        pytest.param(A5_09_05, "01F4010A", id="a5_09_05_formaldehyde"),
        pytest.param(A5_09_05, "01F4FF0A", id="a5_09_05_ozone"),
        pytest.param(A5_09_05, "01F4150A", id="a5_09_05_reserved_21"),
        pytest.param(A5_09_05, "01F41C0A", id="a5_09_05_reserved_28"),
        pytest.param(A5_09_0C, "01F4010A", id="a5_09_0c_formaldehyde"),
        # 27 is the VOC index in A5-09-05 only; in A5-09-0C it is naphthalene
        pytest.param(A5_09_0C, "01F41B0A", id="a5_09_0c_naphthalene"),
        pytest.param(A5_09_0C, "01F4FF0A", id="a5_09_0c_ozone"),
        pytest.param(A5_09_0C, "01F4150A", id="a5_09_0c_reserved_21"),
        pytest.param(A5_09_0C, "01F4240A", id="a5_09_0c_reserved_36"),
        pytest.param(A5_09_0C, "01F4FE0A", id="a5_09_0c_reserved_254"),
    ],
)
def test_a_specific_gas_is_not_reported(eep: EEP, data: str):
    assert decode(eep, data) == {}


@pytest.mark.parametrize(
    ("eep", "data", "entity"),
    [
        (A5_09_05, "01F4000A", "tvoc"),
        (A5_09_05, "00641B0A", "voc_index"),
        (A5_09_0C, "01F4000A", "tvoc"),
        (A5_09_0C, "01F4000E", "tvoc_mass"),
    ],
)
async def test_observed_on_its_entity(eep: EEP, data: str, entity: str):
    spec = EEP_SPECIFICATIONS[eep]
    observations: list[Observation] = []
    message = EEPHandler(spec).decode(telegram(data))
    for factory in spec.observers:
        factory(SENDER, observations.append).decode(message)
    await settle()  # observers emit on the event loop

    assert [o.entity for o in observations] == [entity]
    assert entity in {e.id for e in spec.entities}


# --- teach-in -----------------------------------------------------------------------------


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    await gateway.start_learning(timeout=5)
    yield gateway
    await gateway.stop()


@pytest.mark.parametrize(
    ("learn_telegram", "eep"),
    [
        # the teach-in telegrams of the Eltako telegram list: FLGTF55E and FLT58
        pytest.param("24600D80", A5_09_0C, id="flgtf55e"),
        pytest.param("24280D80", A5_09_05, id="flt58"),
    ],
)
async def test_eltako_teach_in_selects_the_generic_profile(
    gateway, module, learn_telegram: str, eep: EEP
):
    taught_in: list[tuple[EURID, EEP]] = []
    gateway.add_device_taught_in_callback(
        lambda address, taught: taught_in.append((address, taught))
    )

    module.receive(telegram(learn_telegram))
    await settle()

    assert taught_in == [(SENDER, eep)]


async def test_captured_teach_ins_of_an_flt58_from_its_two_ids(gateway, module):
    taught_in: list[tuple[EURID | BaseAddress, EEP]] = []
    gateway.add_device_taught_in_callback(
        lambda address, taught: taught_in.append((address, taught))
    )

    module.receive(ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("24280D80"), FLT58_VOC))
    module.receive(
        ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("10100D87"), FLT58_CLIMATE)
    )
    await settle()

    assert taught_in == [(FLT58_VOC, A5_09_05), (FLT58_CLIMATE, EEP("A5-04-02"))]
