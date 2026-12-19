"""Tests for A5-30 (digital input) and the Eltako FSM60B water sensor variants."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def message(eep: str, data: str) -> EEPMessage:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    return EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)


def values(eep: str, data: str) -> dict:
    """The observable values of a telegram, by observable."""
    return {o: v.value for o, v in message(eep, data).values.items()}


def fields(eep: str, data: str, names: tuple[str, ...]) -> dict:
    """The decoded values of the named fields of a telegram, by field ID."""
    decoded = message(eep, data).decoded
    return {name: decoded[name].value for name in names}


@pytest.mark.parametrize(
    ("data", "is_open", "battery_low"),
    [
        pytest.param("00FF0008", False, False, id="closed_battery_ok"),
        pytest.param("0000FF08", True, True, id="open_battery_low"),
        pytest.param("0079C308", False, False, id="upper_limit_of_closed"),
        pytest.param("0078C408", True, True, id="lower_limit_of_open"),
    ],
)
def test_a5_30_01_contact_and_battery(data: str, is_open: bool, battery_low: bool):
    assert values("A5-30-01", data) == {
        Observable.CONTACT_STATE: is_open,
        Observable.BATTERY_LOW: battery_low,
    }


@pytest.mark.parametrize(
    ("data", "is_open"),
    [
        pytest.param("00000008", False, id="closed"),
        pytest.param("00000009", True, id="open"),
        pytest.param("FFFFFFF8", False, id="unused_bits_ignored"),
    ],
)
def test_a5_30_02_contact(data: str, is_open: bool):
    assert values("A5-30-02", data) == {Observable.CONTACT_STATE: is_open}


@pytest.mark.parametrize(
    ("data", "temperature"),
    [
        pytest.param("00FF0008", 0.0, id="coldest"),
        pytest.param("00000008", 40.0, id="warmest"),
    ],
)
def test_a5_30_03_temperature(data: str, temperature: float):
    assert values("A5-30-03", data) == {
        Observable.TEMPERATURE: pytest.approx(temperature)
    }


def test_a5_30_03_inputs_are_decoded_but_not_interpreted():
    assert fields("A5-30-03", "00001508", ("WA0", "DI3", "DI2", "DI1", "DI0")) == {
        "WA0": "High",
        "DI3": "Low",
        "DI2": "High",
        "DI1": "Low",
        "DI0": "High",
    }
    assert set(values("A5-30-03", "00001508")) == {Observable.TEMPERATURE}


@pytest.mark.parametrize(
    ("data", "water"),
    [
        pytest.param("00000F08", True, id="wake_low_is_water"),
        pytest.param("00001F08", False, id="wake_high_is_no_water"),
        pytest.param("00000008", True, id="inputs_do_not_count_for_water"),
        pytest.param("00001008", False, id="inputs_do_not_count_for_no_water"),
    ],
)
def test_fsm60b_a5_30_03_reports_water(data: str, water: bool):
    assert values("A5-30-03.ELTAKO.FSM60B", data) == {Observable.WATER_DETECTED: water}


@pytest.mark.parametrize(
    ("data", "water", "battery_low"),
    [
        pytest.param("00FF0008", True, False, id="closed_is_water"),
        pytest.param("00FFFF08", False, False, id="open_is_no_water"),
        pytest.param("0000FF08", False, True, id="battery_low"),
    ],
)
def test_fsm60b_a5_30_01_reports_water_and_battery(
    data: str, water: bool, battery_low: bool
):
    assert values("A5-30-01.ELTAKO.FSM60B", data) == {
        Observable.WATER_DETECTED: water,
        Observable.BATTERY_LOW: battery_low,
    }


# The telegrams below were captured from an FSM60B, its probe FWS60 in a glass of water.


@pytest.mark.parametrize(
    ("eep", "data", "water"),
    [
        pytest.param("A5-30-03.ELTAKO.FSM60B", "00000F08", True, id="a5_30_03_water"),
        pytest.param("A5-30-03.ELTAKO.FSM60B", "00001F08", False, id="a5_30_03_dry"),
        pytest.param("A5-30-01.ELTAKO.FSM60B", "0090000E", True, id="a5_30_01_water"),
        pytest.param("A5-30-01.ELTAKO.FSM60B", "0090FF0E", False, id="a5_30_01_dry"),
        pytest.param(
            "A5-30-03.ELTAKO.FSM60B",
            "0090000E",
            True,
            id="a5_30_01_water_read_as_a5_30_03",
        ),
        pytest.param(
            "A5-30-03.ELTAKO.FSM60B",
            "0090FF0E",
            False,
            id="a5_30_01_dry_read_as_a5_30_03",
        ),
    ],
)
def test_fsm60b_telegrams_of_a_device(eep: str, data: str, water: bool):
    """The listed A5-30-03 variant reads the water state of either jumper setting."""
    assert values(eep, data)[Observable.WATER_DETECTED] is water


def test_fsm60b_battery_of_a_device_is_not_low():
    assert values("A5-30-01.ELTAKO.FSM60B", "0090000E")[Observable.BATTERY_LOW] is False


@pytest.mark.parametrize(
    ("data", "eep"),
    [
        pytest.param("C0180D85", "A5-30-03", id="factory_setting"),
        pytest.param("C0080D85", "A5-30-01", id="jumper_on_a5_30_01"),
    ],
)
def test_fsm60b_teach_in_telegram_names_the_profile_of_the_jumper(data: str, eep: str):
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)

    assert telegram.is_learning_telegram
    assert FourBSTeachInTelegram.from_erp1(telegram).eep == EEP(
        eep, Manufacturer.ELTAKO
    )


def test_teach_in_telegram_is_not_data():
    # DB0.3 (LRN) = 0: teach-in, which the gateway does not decode as data
    assert ERP1Telegram(
        RORG.RORG_4BS, bytes.fromhex("C0182D80"), SENDER
    ).is_learning_telegram
    assert not ERP1Telegram(
        RORG.RORG_4BS, bytes.fromhex("00000F08"), SENDER
    ).is_learning_telegram


def test_fsm60b_is_listed_with_its_factory_setting():
    assert any(
        d.manufacturer == Manufacturer.ELTAKO
        and d.model == "FSM60B"
        and d.eep == EEP("A5-30-03.ELTAKO.FSM60B")
        for d in DEVICE_TYPES.values()
    )


def entity_ids(eep: str) -> set[str]:
    return {entity.id for entity in EEP_SPECIFICATIONS[EEP(eep)].entities}


# --- A5-30-04: 3 digital inputs and an 8-bit value, not interpreted ------------------------


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(
            "00007F0D",
            {"DV0": 127.0, "DI2": "High", "DI1": "Low", "DI0": "High"},
            id="mixed",
        ),
        pytest.param(
            "FFFFFF0A",
            {"DV0": 255.0, "DI2": "Low", "DI1": "High", "DI0": "Low"},
            id="unused_bits_ignored",
        ),
    ],
)
def test_a5_30_04_inputs_are_decoded_but_not_interpreted(data: str, expected: dict):
    assert fields("A5-30-04", data, ("DV0", "DI2", "DI1", "DI0")) == expected
    assert values("A5-30-04", data) == {}
    assert entity_ids("A5-30-04") == set()


# --- A5-30-05: supply voltage 0...3.3 V, signal type and index, no input state -------------


@pytest.mark.parametrize(
    ("data", "voltage", "signal_type", "index"),
    [
        pytest.param("00000008", 0.0, "Normal signal", 0.0, id="lowest"),
        pytest.param("00FF8508", 3.3, "Heartbeat signal", 5.0, id="highest_heartbeat"),
        pytest.param(
            "FF807F08", 128 / 255 * 3.3, "Normal signal", 127.0, id="last_index"
        ),
    ],
)
def test_a5_30_05_supply_voltage_and_signal(
    data: str, voltage: float, signal_type: str, index: float
):
    assert values("A5-30-05", data) == {Observable.VOLTAGE: pytest.approx(voltage)}
    assert fields("A5-30-05", data, ("ST", "IOS")) == {
        "ST": signal_type,
        "IOS": index,
    }


def test_a5_30_05_has_a_supply_voltage_entity():
    assert entity_ids("A5-30-05") == {"supply_voltage"}


# --- A5-30-06: contact (0 = open), index, type and retransmission --------------------------


@pytest.mark.parametrize(
    ("data", "is_open", "expected"),
    [
        pytest.param(
            "00000008",
            True,
            {"IDX": 0.0, "TYP": "Trigger event", "RT": 0.0},
            id="open_first_telegram",
        ),
        pytest.param(
            "0000F308",
            False,
            {"IDX": 7.0, "TYP": "Trigger event", "RT": 3.0},
            id="closed_retransmission",
        ),
        pytest.param(
            "FFFF58F8",
            True,
            {"IDX": 5.0, "TYP": "Heartbeat", "RT": 0.0},
            id="heartbeat_has_the_state_unused_bits_ignored",
        ),
    ],
)
def test_a5_30_06_contact(data: str, is_open: bool, expected: dict):
    assert values("A5-30-06", data) == {Observable.CONTACT_STATE: is_open}
    assert fields("A5-30-06", data, ("IDX", "TYP", "RT")) == expected


def test_a5_30_06_has_a_contact_entity():
    assert entity_ids("A5-30-06") == {"contact_state"}
