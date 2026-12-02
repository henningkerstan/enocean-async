"""Tests for telegrams with another RORG than the EEP's, and for the Eltako FSB, which sends them."""

from fake_esp3 import install, settle
import pytest

from enocean_async import EEP, EURID, DeviceType, Gateway, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.profile import (
    EEPDataField,
    EEPTelegram,
    SimpleProfileSpecification,
)
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")

SPEC_WITH_ANOTHER_RORG = SimpleProfileSpecification(
    eep=EEP("A5-02-05"),
    name="4BS profile whose device confirms with RPS",
    datafields=[
        EEPDataField(
            id="TMP",
            name="Temperature",
            offset=16,
            size=8,
            observable=Observable.TEMPERATURE,
        )
    ],
    other_rorg_telegrams={
        RORG.RORG_RPS: EEPTelegram(
            name="Confirmation",
            datafields=[EEPDataField(id="CONF", name="Confirmation", offset=0, size=8)],
        )
    },
)


def test_telegram_with_another_rorg_is_decoded_with_its_own_fields():
    telegram = ERP1Telegram(RORG.RORG_RPS, bytes([0x70]), SENDER)

    message = EEPHandler(SPEC_WITH_ANOTHER_RORG).decode(telegram)

    assert message.raw == {"CONF": 0x70}
    assert message.message_type.description == "Confirmation"
    assert Observable.TEMPERATURE not in message.values


def test_telegram_with_the_eeps_own_rorg_is_decoded_as_before():
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes([0, 0, 0x80, 0x08]), SENDER)

    message = EEPHandler(SPEC_WITH_ANOTHER_RORG).decode(telegram)

    assert message.raw == {"TMP": 0x80}
    assert Observable.TEMPERATURE in message.values


def test_profile_declares_no_other_rorg_telegrams_by_default():
    assert EEP_SPECIFICATIONS[EEP("A5-02-05")].other_rorg_telegrams == {}


def test_telegram_with_an_undeclared_rorg_is_ignored():
    telegram = ERP1Telegram(RORG.RORG_1BS, bytes([0x09]), SENDER)

    message = EEPHandler(SPEC_WITH_ANOTHER_RORG).decode(telegram)

    assert message.message_type is None
    assert message.raw == {}
    assert message.values == {}


@pytest.mark.parametrize(
    ("eep", "rorg", "data"),
    [
        # the second telegram of an Eltako FFKB: DB3 energy storage, DB2 battery, 0..5 V
        # (Eltako telegram list); D5-00-01 would read the lowest bit of DB3 as the contact
        pytest.param("D5-00-01", RORG.RORG_4BS, "C8800008", id="4bs_for_1bs_even"),
        pytest.param("D5-00-01", RORG.RORG_4BS, "C9800008", id="4bs_for_1bs_odd"),
        pytest.param("F6-02-01", RORG.RORG_1BS, "09", id="1bs_for_rps"),
        pytest.param("A5-02-05", RORG.RORG_RPS, "70", id="rps_for_4bs"),
    ],
)
def test_profile_reads_nothing_from_an_undeclared_rorg(eep: str, rorg: RORG, data: str):
    telegram = ERP1Telegram(rorg, bytes.fromhex(data), SENDER)

    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)

    # no field is read: observers that read raw or decoded fields (buttons) get nothing either
    assert message.raw == {}
    assert message.decoded == {}
    assert message.values == {}


async def test_gateway_reports_no_contact_state_from_a_voltage_telegram(monkeypatch):
    module = install(monkeypatch)
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    try:
        states: list[object] = []

        def collect(observation: Observation) -> None:
            if Observable.CONTACT_STATE in observation.values:
                states.append(observation.values[Observable.CONTACT_STATE])

        gateway.add_observation_callback(collect)
        gateway.add_device(SENDER, DeviceType.generic(EEP("D5-00-01")))

        # without the check, this voltage telegram would read as "open" (True)
        module.receive(ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("C8800008"), SENDER))
        module.receive(ERP1Telegram(RORG.RORG_1BS, bytes([0x09]), SENDER))  # closed
        await settle()
    finally:
        await gateway.stop()

    assert states == [False]


# ---------------------------------------------------------------------------
# Eltako FSB (FSB14, FSB61, FSB71): a 4BS profile with RPS confirmations
# ---------------------------------------------------------------------------

FSB = EEP("A5-3F-7F.ELTAKO.FSB")


def decode_fsb(rorg: RORG, data: str, config: dict | None = None) -> dict:
    telegram = ERP1Telegram(rorg, bytes.fromhex(data), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[FSB]).decode(telegram, config)
    return {observable: value.value for observable, value in message.values.items()}


@pytest.mark.parametrize(
    ("data", "state"),
    [
        pytest.param("01", "opening", id="started_up"),
        pytest.param("02", "closing", id="started_down"),
        pytest.param("70", "open", id="upper_end_position"),
        pytest.param("50", "closed", id="lower_end_position"),
    ],
)
def test_fsb_rps_confirmation_gives_the_cover_state(data: str, state: str):
    assert decode_fsb(RORG.RORG_RPS, data) == {Observable.COVER_STATE: state}


@pytest.mark.parametrize("data", ["00", "30", "10", "FF"])
def test_fsb_other_rps_telegram_gives_no_cover_state(data: str):
    assert decode_fsb(RORG.RORG_RPS, data) == {}


@pytest.mark.parametrize(
    ("data", "config"),
    [
        pytest.param("0020020A", None, id="3.2_s_down"),
        pytest.param("0078010A", None, id="12_s_up"),
        pytest.param("0078010E", None, id="blocked"),
        # also after more than the configured travel time: a full movement ends
        # with the RPS telegram of an end position, never with this one
        pytest.param("0384010A", {"max_travel_time": 60}, id="longer_than_travel_time"),
        pytest.param("0064020A", {"max_travel_time": None}, id="no_travel_time_set"),
    ],
)
def test_fsb_status_telegram_means_the_cover_was_stopped(
    data: str, config: dict | None
):
    assert decode_fsb(RORG.RORG_4BS, data, config) == {
        Observable.COVER_STATE: "stopped"
    }


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("FFF80D80", id="learn_telegram"),
        pytest.param("00200102", id="teach_in_bit"),
        pytest.param("0020000A", id="direction_0"),
        pytest.param("0020030A", id="direction_3"),
    ],
)
def test_fsb_learn_telegram_and_unknown_direction_give_no_cover_state(data: str):
    assert decode_fsb(RORG.RORG_4BS, data) == {}
