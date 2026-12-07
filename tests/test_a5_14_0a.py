"""Tests for A5-14-0A (window/door sensor with states, supply voltage and vibration)."""

from fake_esp3 import FakeESP3Module, install, settle
import pytest

from enocean_async import EEP, EURID, Gateway, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
A5_14_0A = EEP("A5-14-0A")


def telegram(data: str) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)


def decode(data: str, eep: EEP = A5_14_0A) -> dict:
    message = EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram(data))
    return {observable: value.value for observable, value in message.values.items()}


@pytest.mark.parametrize(
    ("data", "state", "vibration", "voltage"),
    [
        # DB0 as in Eltako's telegram list for the mTronic: 0x08, 0x0A, 0x0E; DB0.0 = alarm
        pytest.param("96000008", "closed", False, 3.0, id="closed"),
        pytest.param("0000000A", "tilted", False, 0.0, id="tilted"),
        pytest.param("FA00000E", "open", False, 5.0, id="open"),
        pytest.param("96000009", "closed", True, 3.0, id="closed_vibration"),
        pytest.param("9600000B", "tilted", True, 3.0, id="tilted_vibration"),
        pytest.param("9600000F", "open", True, 3.0, id="open_vibration"),
    ],
)
def test_window_state_vibration_and_supply_voltage(
    data: str, state: str, vibration: bool, voltage: float
):
    values = decode(data)

    assert values == {
        Observable.WINDOW_STATE: state,
        Observable.VIBRATION: vibration,
        Observable.VOLTAGE: pytest.approx(voltage),
    }
    assert type(values[Observable.VIBRATION]) is bool


def test_reserved_contact_value_gives_no_window_state_but_vibration():
    values = decode("9600000D")

    assert Observable.WINDOW_STATE not in values
    assert values[Observable.VIBRATION] is True


def test_teach_in_telegram_gives_no_window_state():
    # the learn telegram of the mTronic in Eltako's telegram list; the gateway handles a
    # teach-in telegram before any decoding, see test_mtronic_teach_in_selects_a5_14_0a
    values = decode("50501680")

    assert Observable.WINDOW_STATE not in values


def test_a5_14_09_has_no_vibration():
    values = decode("96000009", EEP("A5-14-09"))

    assert Observable.VIBRATION not in values
    assert values[Observable.WINDOW_STATE] == "closed"


def test_entities():
    spec = EEP_SPECIFICATIONS[A5_14_0A]

    assert [entity.id for entity in spec.entities] == [
        "supply_voltage",
        "window_state",
        "vibration",
    ]


def test_eltako_mtronic_is_listed():
    device_type = DEVICE_TYPES["ELTAKO/MTRONIC"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == A5_14_0A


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


async def test_mtronic_teach_in_selects_a5_14_0a(gateway, module):
    # the mTronic's learn telegram names FUNC 0x14, TYPE 0x0A and manufacturer 0x016
    taught_in: list[tuple[EURID, EEP]] = []
    gateway.add_device_taught_in_callback(
        lambda address, eep: taught_in.append((address, eep))
    )

    module.receive(telegram("50501680"))
    await settle()

    assert taught_in == [(SENDER, A5_14_0A)]


# --- mTronic, captured from a device on 2026-12-07 -----------------------------------------

# Mode 1 (factory setting): locked 0x08, tilted 0x0A, open 0x0E; the burglary alarm (DB0.0)
# came with open as 0x0F, for example when the magnet was lifted off the locked mark. Mode 3:
# closed 0x08, open 0x0E. Status 0x00; two status telegrams 15 minutes apart.


@pytest.mark.parametrize(
    ("data", "state", "vibration", "voltage"),
    [
        pytest.param("7D00000E", "open", False, 2.5, id="status"),
        pytest.param("7D00000A", "tilted", False, 2.5, id="tilted"),
        pytest.param("9A000008", "closed", False, 3.08, id="locked_or_closed"),
        pytest.param("A100000F", "open", True, 3.22, id="open_alarm"),
    ],
)
def test_captured_telegrams_of_an_mtronic(
    data: str, state: str, vibration: bool, voltage: float
):
    assert decode(data, DEVICE_TYPES["ELTAKO/MTRONIC"].eep) == {
        Observable.WINDOW_STATE: state,
        Observable.VIBRATION: vibration,
        Observable.VOLTAGE: pytest.approx(voltage),
    }


def test_captured_msc_telegram_after_the_teach_in_of_an_mtronic_is_ignored():
    # each teach-in of an mTronic was followed by this manufacturer-specific telegram,
    # beginning 00 D0; its meaning is not documented
    msc = ERP1Telegram(RORG.RORG_MSC, bytes.fromhex("00D0FF0000040A"), SENDER)

    message = EEPHandler(EEP_SPECIFICATIONS[A5_14_0A]).decode(msc)

    assert message.values == {}
