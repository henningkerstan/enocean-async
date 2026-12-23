"""Tests for the answers of an Eltako actuator to a learn telegram (protocol/erp1/gateway_teach_in.py)."""

import pytest

from enocean_async import EURID, BaseAddress, GatewayTeachInResult, SenderAddress
from enocean_async.protocol.erp1.gateway_teach_in import teach_in_answer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

ACTUATOR = EURID("01:02:03:04")
SENDER = BaseAddress("FF:80:12:85")


def answer(
    rorg: RORG, data: str, sender: SenderAddress = SENDER
) -> GatewayTeachInResult | None:
    return teach_in_answer(ERP1Telegram(rorg, bytes.fromhex(data), ACTUATOR), sender)


@pytest.mark.parametrize(
    ("rorg", "data", "expected"),
    [
        # 4BS acknowledgement: the lower 24 bits of the sender it learned, then 0x08
        pytest.param(
            RORG.RORG_4BS,
            "80128508",
            GatewayTeachInResult.ACKNOWLEDGED,
            id="acknowledgement",
        ),
        pytest.param(RORG.RORG_4BS, "80128608", None, id="another_sender_learned"),
        pytest.param(RORG.RORG_4BS, "80128509", None, id="db0_not_0x08"),
        # a dimmer's status, off: DB0 0x08 as in an acknowledgement, DB3..DB1 tell it apart
        pytest.param(RORG.RORG_4BS, "02320008", None, id="dimmer_status_off"),
        # the teach-in status of Eltako (MSC, manufacturer 0x00D); captured from an actuator
        # in learn mode that learned a sender
        pytest.param(
            RORG.RORG_MSC,
            "00D0FE030400",
            GatewayTeachInResult.ACKNOWLEDGED,
            id="id_learned",
        ),
        # FHEM: "4BS teach-in not accepted"
        pytest.param(
            RORG.RORG_MSC,
            "00D0FEFC0100",
            GatewayTeachInResult.REJECTED,
            id="not_accepted",
        ),
        # captured from an Eltako FSSG-230V: learn mode started, open, closed
        pytest.param(RORG.RORG_MSC, "00D0FF00000410", None, id="learn_mode_started"),
        pytest.param(RORG.RORG_MSC, "00D0FE0303010076", None, id="learn_mode_open"),
        pytest.param(RORG.RORG_MSC, "00D0FE0303000000", None, id="learn_mode_closed"),
        # the same status from another manufacturer (EnOcean, 0x00B)
        pytest.param(RORG.RORG_MSC, "00B0FE030400", None, id="other_manufacturer"),
        pytest.param(RORG.RORG_MSC, "00D0FE", None, id="too_short"),
        # a relay's confirmation: on
        pytest.param(RORG.RORG_RPS, "70", None, id="relay_confirmation"),
    ],
)
def test_answer(rorg: RORG, data: str, expected: GatewayTeachInResult | None):
    assert answer(rorg, data) is expected


def test_only_the_lower_24_bits_of_the_sender_are_acknowledged():
    """The acknowledgement has room for 3 bytes; a base ID's first byte is always FF."""
    assert answer(RORG.RORG_4BS, "80128508", EURID("05:80:12:85")) is (
        GatewayTeachInResult.ACKNOWLEDGED
    )
