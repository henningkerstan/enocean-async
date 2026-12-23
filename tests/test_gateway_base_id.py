"""Sender slots of the highest base ID FF:FF:FF:80: its offset 127 would be the broadcast address."""

import logging

from fake_esp3 import BASE_ID, MODULE_EURID, FakeESP3Module, install
import pytest

from enocean_async import EEP, EURID, BaseAddress, DeviceType, Gateway

HIGHEST_BASE_ID = BaseAddress("FF:FF:FF:80")


@pytest.fixture
def module(module: FakeESP3Module) -> FakeESP3Module:
    """The shared fake module, with the highest base ID."""
    module.base_id = HIGHEST_BASE_ID
    return module


def test_sender_slots_end_below_the_broadcast_address(gateway):
    senders = list(gateway.sender_slots)

    assert senders[0] == MODULE_EURID
    assert senders[1] == HIGHEST_BASE_ID
    assert senders[-1] == BaseAddress("FF:FF:FF:FE")
    assert len(senders) == 1 + 127


def test_learning_sender_options_end_with_offset_126(gateway):
    values = [value for value, _, _ in gateway.learning_sender_options()]

    assert values[-2:] == ["126", "eurid"]
    assert "127" not in values


def sender_choices(entities, entity_id: str) -> tuple[str, ...]:
    return next(e for e in entities if e.id == entity_id).config_spec.options


@pytest.mark.parametrize("entity_id", ["learning_sender", "default_sender"])
def test_gateway_sender_choices_end_with_offset_126(gateway, entity_id):
    choices = sender_choices(gateway.gateway_entities, entity_id)

    assert choices[-2:] == ("126", "eurid")
    assert "127" not in choices


def test_device_sender_slot_choices_end_with_offset_126(gateway):
    device = EURID("01:23:45:67")
    gateway.add_device(device, DeviceType.generic(EEP("A5-38-08")))

    choices = sender_choices(gateway.device_spec(device).entities, "sender_slot")

    assert choices[-2:] == ("126", "eurid")
    assert "127" not in choices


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
        choices = sender_choices(gateway.gateway_entities, "learning_sender")
    finally:
        await gateway.stop()

    assert senders[-1] == BaseAddress(int(BASE_ID) + 127)
    assert len(senders) == 1 + 128
    assert values[-2:] == ["127", "eurid"]
    assert choices[-2:] == ("127", "eurid")


def test_sender_choices_before_start_offer_all_128_offsets():
    """The base ID is not known yet, so none of its offsets is left out."""
    choices = sender_choices(Gateway("/dev/null").gateway_entities, "default_sender")

    assert choices == ("auto", *(str(offset) for offset in range(128)), "eurid")
