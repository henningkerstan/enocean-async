"""Sender slots of the highest base ID FF:FF:FF:80: its offset 127 would be the broadcast address."""

import logging

from fake_esp3 import BASE_ID, MODULE_EURID, FakeESP3Module, install
import pytest

from enocean_async import EEP, EURID, BaseAddress, BroadcastAddress, DeviceType, Gateway
from enocean_async.address import Address

HIGHEST_BASE_ID = BaseAddress("FF:FF:FF:80")


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    module = install(monkeypatch)
    module.base_id = HIGHEST_BASE_ID
    return module


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    yield gateway
    await gateway.stop()


def test_sender_slots_end_below_the_broadcast_address(gateway):
    senders = list(gateway.sender_slots)

    assert senders[0] == MODULE_EURID
    assert senders[1] == HIGHEST_BASE_ID
    assert senders[-1] == BaseAddress("FF:FF:FF:FE")
    assert len(senders) == 1 + 127
    assert gateway.receive_only is False


def test_learning_sender_options_end_with_offset_126(gateway):
    values = [value for value, _, _ in gateway.learning_sender_options()]

    assert values[-2:] == ["126", "eurid"]
    assert "127" not in values


@pytest.mark.parametrize("key", ["learning_sender", "default_sender"])
def test_gateway_sender_config_rejects_offset_127(gateway, key):
    with pytest.raises(ValueError, match="0–126"):
        gateway.set_gateway_config(key, "127")


def test_device_sender_slot_rejects_offset_127(gateway):
    device = EURID("01:23:45:67")
    gateway.add_device(device, DeviceType.generic(EEP("A5-38-08")))

    with pytest.raises(ValueError, match="0–126"):
        gateway.set_device_config(device, "sender_slot", "127")
    gateway.set_device_config(device, "sender_slot", "126")

    assert device in gateway.sender_slots[BaseAddress("FF:FF:FF:FE")]


async def test_receive_only_module_without_base_id_starts(monkeypatch):
    module = install(monkeypatch)
    module.base_id = BroadcastAddress()
    gateway = Gateway("/dev/null")
    assert gateway.receive_only is None

    await gateway.start(auto_reconnect=False)
    try:
        assert gateway.receive_only is True
        assert gateway.base_id is None
        assert gateway.eurid == MODULE_EURID
        assert gateway.device_address == MODULE_EURID
        assert gateway.sender_slots == {}
        assert await gateway.fetch_base_id() is None
    finally:
        await gateway.stop()


async def test_invalid_base_id_fails_every_start(monkeypatch):
    """A failed read is not cached: a second start() asks the module again and fails again."""
    module = install(monkeypatch)
    module.base_id = Address("12:34:56:78")
    gateway = Gateway("/dev/null")

    for _ in range(2):
        with pytest.raises(ConnectionError, match="base ID"):
            await gateway.start(auto_reconnect=False)

    assert gateway.receive_only is None
    assert gateway.base_id is None


async def test_learning_starts_when_all_126_slots_are_taken(gateway, caplog):
    for offset in range(1, 127):
        gateway.add_device(
            EURID(0x01000000 + offset),
            DeviceType.generic(EEP("A5-38-08")),
            sender=BaseAddress(int(HIGHEST_BASE_ID) + offset),
        )

    with caplog.at_level(logging.INFO):
        await gateway.start_learning()

    assert "no sender-addressed slots are available" in caplog.text
    gateway.stop_learning()


# --- another base ID keeps all 128 slots ------------------------------------------------


async def test_other_base_id_has_128_slots(monkeypatch):
    install(monkeypatch)
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    try:
        senders = list(gateway.sender_slots)
        values = [value for value, _, _ in gateway.learning_sender_options()]
    finally:
        await gateway.stop()

    assert senders[-1] == BaseAddress(int(BASE_ID) + 127)
    assert len(senders) == 1 + 128
    assert values[-2:] == ["127", "eurid"]
