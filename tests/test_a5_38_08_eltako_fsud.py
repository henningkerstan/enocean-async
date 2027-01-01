"""Tests for the Eltako FSUD variant of A5-38-08: the dimmer variant with the FSUD's learn telegram."""

from dataclasses import fields

from fake_esp3 import settle

from enocean_async import EEP, EURID, Observable, SendLearnTelegram
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
DIMMER = EEP("A5-38-08.ELTAKO")
FSUD = EEP("A5-38-08.ELTAKO.FSUD")


def test_learn_telegram_of_the_telegram_list():
    # Eltako's telegram list: "nur FSUD-230V: 0x02, 0x00, 0x00, 0x00"
    assert EEP_SPECIFICATIONS[FSUD].learn_telegram_payload == bytes.fromhex("02000000")
    assert EEP_SPECIFICATIONS[DIMMER].learn_telegram_payload == bytes.fromhex(
        "E0400D80"
    )


def test_everything_else_is_the_dimmer_variant():
    fsud, dimmer = EEP_SPECIFICATIONS[FSUD], EEP_SPECIFICATIONS[DIMMER]
    differ = {
        f.name
        for f in fields(fsud)
        if getattr(fsud, f.name) is not getattr(dimmer, f.name)
        and getattr(fsud, f.name) != getattr(dimmer, f.name)
    }

    # it is not known whether the FSUD acknowledges a teach-in as the other dimmers do
    assert differ == {"eep", "name", "learn_telegram_payload", "acknowledges_teach_in"}
    assert fsud.name == "Dimmer (Eltako FSUD)"


def test_fsud_is_listed():
    device_type = DEVICE_TYPES["ELTAKO/FSUD"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == FSUD


async def test_fsud_is_taught_in_and_confirms(gateway, module):
    states: list[tuple[str, object]] = []
    gateway.add_observation_callback(
        lambda o: (
            states.append((o.entity, o.values[Observable.SWITCH_STATE]))
            if o.device == SENDER and Observable.SWITCH_STATE in o.values
            else None
        )
    )
    gateway.add_device(SENDER, DEVICE_TYPES["ELTAKO/FSUD"])

    await gateway.send_instruction(SENDER, SendLearnTelegram())
    # the RPS confirmation the telegram list gives the dimmers, the FSUD among them: 0x70 on
    module.receive(ERP1Telegram(RORG.RORG_RPS, bytes([0x70]), SENDER))
    await settle()

    assert [t.telegram_data.hex() for t in module.sent_telegrams] == ["02000000"]
    assert states == [("light", True)]
