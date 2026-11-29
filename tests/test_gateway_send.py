"""Sending commands at the Gateway (module simulated on the serial level)."""

from fake_esp3 import FakeESP3Module, install
import pytest

from enocean_async import (
    EEP,
    EURID,
    DeviceType,
    Gateway,
    LearnTelegram,
    SetSwitchOutput,
)

SWITCH = EURID("01:23:45:67")
# Eltako dimmer: sender-addressed, it learns a sender of the gateway
DIMMER = EURID("01:23:45:68")


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-00")))
    gateway.add_device(DIMMER, DeviceType.generic(EEP("A5-38-08.ELTAKO")))
    yield gateway
    await gateway.stop()


def senders_in_use(gateway: Gateway) -> dict:
    return {
        sender: devices for sender, devices in gateway.sender_slots.items() if devices
    }


async def test_command_is_sent_when_connected(gateway, module):
    result = await gateway.send_command(SWITCH, SetSwitchOutput(output_value=100))

    assert len(module.sent_telegrams) == 1
    assert module.sent_telegrams[0].destination == SWITCH
    assert result.duration_ms is not None


async def test_command_raises_when_the_connection_is_lost(gateway, module):
    gateway.connection_lost(None)

    with pytest.raises(ConnectionError):
        await gateway.send_command(SWITCH, SetSwitchOutput(output_value=100))

    assert module.sent_telegrams == []


async def test_learn_telegram_allocates_no_sender_slot_when_not_connected(
    gateway, module
):
    """A sender slot is allocated only for a learn telegram that is actually sent."""
    in_use = senders_in_use(gateway)
    gateway.connection_lost(None)

    with pytest.raises(ConnectionError):
        await gateway.send_command(DIMMER, LearnTelegram())

    assert module.sent_telegrams == []
    assert senders_in_use(gateway) == in_use


async def test_learn_telegram_allocates_a_sender_slot_when_connected(gateway, module):
    in_use = senders_in_use(gateway)

    await gateway.send_command(DIMMER, LearnTelegram())

    assert len(module.sent_telegrams) == 1
    new = {s: d for s, d in senders_in_use(gateway).items() if s not in in_use}
    assert list(new.values()) == [[DIMMER]]
    assert module.sent_telegrams[0].sender in new
