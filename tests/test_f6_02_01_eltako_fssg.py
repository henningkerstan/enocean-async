"""Tests for the Eltako FSSG-230V signal generator (F6-02-01.ELTAKO.FSSG)."""

from fake_esp3 import settle
import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.entity import EntityType

SENDER = EURID("01:02:03:04")
FSSG = EEP("F6-02-01.ELTAKO.FSSG")
# the FSSG sent every confirmation with status 0x30
STATUS = 0x30


def telegram(data: int, status: int = STATUS) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status=status)


def values(message_telegram: ERP1Telegram) -> dict:
    message = EEPHandler(EEP_SPECIFICATIONS[FSSG]).decode(message_telegram)
    return {observable: value.value for observable, value in message.values.items()}


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        # captured from a device on 2026-12-08
        pytest.param(0x30, {Observable.ALARM_ARMED: True}, id="readiness_on"),
        pytest.param(0x10, {Observable.ALARM_ARMED: False}, id="readiness_off"),
        pytest.param(0x50, {Observable.SWITCH_STATE: False}, id="relay_off"),
        # the manual's relay on; not captured
        pytest.param(0x70, {Observable.SWITCH_STATE: True}, id="relay_on"),
    ],
)
def test_confirmations(data: int, expected: dict):
    assert values(telegram(data)) == expected


@pytest.mark.parametrize("status", [0x30, 0x20, 0x00])
def test_status_byte_plays_no_part(status: int):
    assert values(telegram(0x30, status)) == {Observable.ALARM_ARMED: True}


@pytest.mark.parametrize("data", [0x00, 0x15, 0x37])
def test_other_rocker_codes_give_nothing(data: int):
    assert values(telegram(data)) == {}


def test_captured_msc_telegram_gives_nothing():
    # sent at plug-in; its layout is not documented
    msc = ERP1Telegram(RORG.RORG_MSC, bytes.fromhex("00D0FE0303010076"), SENDER)

    assert values(msc) == {}


async def test_captured_switching_on_is_observed_on_both_entities():
    """After a rocker's 'top', the FSSG sent 0x50 (relay off) and then 0x30 (readiness on)."""
    spec = EEP_SPECIFICATIONS[FSSG]
    observations: list[Observation] = []
    observers = [factory(SENDER, observations.append) for factory in spec.observer_factories]
    for data in (0x50, 0x30):
        message = EEPHandler(spec).decode(telegram(data))
        for observer in observers:
            observer.decode(message)
    await settle()  # observers emit on the event loop

    assert [(o.entity, next(iter(o.values.values()))) for o in observations] == [
        ("relay", False),
        ("alarm_armed", True),
    ]


def test_fssg_is_listed():
    device_type = DEVICE_TYPES["ELTAKO/FSSG"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == FSSG


def test_entities_are_binary_sensors():
    entities = {entity.id: entity for entity in EEP_SPECIFICATIONS[FSSG].entities}

    assert set(entities) == {"alarm_armed", "relay"}
    assert all(entity.entity_type is EntityType.BINARY for entity in entities.values())
