"""Sending commands at the Gateway (module simulated on the serial level)."""

from fake_esp3 import BASE_ID
import pytest

from enocean_async import (
    EEP,
    EURID,
    BaseAddress,
    DeviceType,
    Gateway,
    SendLearnTelegram,
    SetActuatorOutput,
)
from enocean_async.gateway import SendResult
from enocean_async.protocol.esp3.response import ResponseCode, ResponseTelegram

SWITCH = EURID("01:23:45:67")
# Eltako dimmer: sender-addressed, it learns a sender of the gateway
DIMMER = EURID("01:23:45:68")


@pytest.fixture
def gateway(gateway: Gateway) -> Gateway:
    """The shared gateway, with the switch and the dimmer."""
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-00")))
    gateway.add_device(DIMMER, DeviceType.generic(EEP("A5-38-08.ELTAKO")))
    return gateway


def senders_in_use(gateway: Gateway) -> dict:
    return {
        sender: devices for sender, devices in gateway.sender_slots.items() if devices
    }


async def test_command_is_sent_when_connected(gateway, module):
    result = await gateway.send_instruction(SWITCH, SetActuatorOutput(output_value=100))

    assert len(module.sent_telegrams) == 1
    assert module.sent_telegrams[0].destination == SWITCH
    assert result.duration_ms is not None


async def test_command_raises_when_the_connection_is_lost(gateway, module):
    gateway.connection_lost(None)

    with pytest.raises(ConnectionError):
        await gateway.send_instruction(SWITCH, SetActuatorOutput(output_value=100))

    assert module.sent_telegrams == []


async def test_learn_telegram_allocates_no_sender_slot_when_not_connected(
    gateway, module
):
    """A sender slot is allocated only for a learn telegram that is actually sent."""
    in_use = senders_in_use(gateway)
    gateway.connection_lost(None)

    with pytest.raises(ConnectionError):
        await gateway.send_instruction(DIMMER, SendLearnTelegram())

    assert module.sent_telegrams == []
    assert senders_in_use(gateway) == in_use


async def test_learn_telegram_allocates_a_sender_slot_when_connected(gateway, module):
    in_use = senders_in_use(gateway)

    await gateway.send_instruction(DIMMER, SendLearnTelegram())

    assert len(module.sent_telegrams) == 1
    new = {s: d for s, d in senders_in_use(gateway).items() if s not in in_use}
    assert list(new.values()) == [[DIMMER]]
    assert module.sent_telegrams[0].sender in new


# --- commands that cannot be sent ----------------------------------------------------------


async def test_command_to_an_unknown_device_is_refused(gateway, module):
    with pytest.raises(ValueError):
        await gateway.send_instruction(
            EURID("01:23:45:69"), SetActuatorOutput(output_value=1)
        )

    assert module.sent_telegrams == []


async def test_command_to_a_device_with_an_unsupported_eep_is_refused(gateway, module):
    device = EURID("01:23:45:69")
    gateway.add_device(
        device, DeviceType(manufacturer=None, model="Unknown", eep=EEP("D2-3F-7F"))
    )

    with pytest.raises(ValueError):
        await gateway.send_instruction(device, SetActuatorOutput(output_value=1))

    assert module.sent_telegrams == []


async def test_command_the_eep_does_not_support_is_refused(gateway, module):
    with pytest.raises(ValueError):
        await gateway.send_instruction(DIMMER, SetActuatorOutput(output_value=100))

    assert module.sent_telegrams == []


async def test_learn_telegram_to_a_device_that_has_none_is_refused(gateway, module):
    with pytest.raises(ValueError):
        await gateway.send_instruction(SWITCH, SendLearnTelegram())

    assert module.sent_telegrams == []


# --- senders ---------------------------------------------------------------------------------


async def test_learn_telegram_without_a_free_slot_uses_the_default_sender(
    gateway, module, caplog
):
    for offset in range(1, 128):
        gateway.add_device(
            EURID(0x01000000 + offset),
            DeviceType.generic(EEP("A5-38-08")),
            sender=BaseAddress(int(BASE_ID) + offset),
        )

    await gateway.send_instruction(DIMMER, SendLearnTelegram())

    assert "no free sender slots" in caplog.text
    assert module.sent_telegrams[-1].sender == BASE_ID


async def test_device_added_before_start_gets_the_default_sender(module):
    """Without the base ID, add_device() cannot assign a sender: the first command does."""
    gateway = Gateway("/dev/null")
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-00")))
    await gateway.start(auto_reconnect=False)

    await gateway.send_instruction(SWITCH, SetActuatorOutput(output_value=100))

    assert module.sent_telegrams[-1].sender == BASE_ID
    assert SWITCH in gateway.sender_slots[BASE_ID]
    # as for a device added after start(): its sender_slot names the slot it got
    assert gateway._Gateway__devices[SWITCH].config["sender_slot"] == "0"
    await gateway.stop()


@pytest.mark.parametrize(
    ("response", "confirmed", "refused"),
    [
        (ResponseTelegram(ResponseCode.OK), True, False),
        (ResponseTelegram(ResponseCode.ERROR), False, True),
        (ResponseTelegram(ResponseCode.NOT_SUPPORTED), False, True),
        # no response in time: the module may have sent it
        (None, False, False),
    ],
    ids=["ok", "error", "not_supported", "no_response"],
)
def test_send_result_confirmed_and_refused(
    response: ResponseTelegram | None, confirmed: bool, refused: bool
):
    result = SendResult(response=response, duration_ms=1.0)

    assert (result.confirmed, result.refused) == (confirmed, refused)
