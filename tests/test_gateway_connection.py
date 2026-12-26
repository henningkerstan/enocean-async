"""Tests for the gateway's connection: losing it, reconnecting and stopping (module simulated on the serial level)."""

import asyncio
from collections.abc import Callable
import time

from fake_esp3 import MODULE_EURID, FakeESP3Module, settle
import pytest

from enocean_async import (
    EEP,
    EURID,
    BaseAddress,
    DeviceType,
    Gateway,
    Observable,
    Observation,
)
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.esp3.common_command import CommonCommandCode
from enocean_async.protocol.esp3.packet import ESP3Packet, ESP3PacketType

SENSOR = EURID("01:23:45:67")


@pytest.fixture
def module(module: FakeESP3Module, monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    """The shared fake module, with a short delay before reconnecting."""
    monkeypatch.setattr("enocean_async.gateway._RECONNECT_FIRST_DELAY", 0.01)
    return module


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start()
    yield gateway
    await gateway.stop()


@pytest.fixture
async def observations(gateway: Gateway) -> list[Observation]:
    observed: list[Observation] = []
    gateway.add_observation_callback(observed.append)
    return observed


def reported(observations: list[Observation], entity: str) -> list:
    """The values the gateway reported for one of its own entities, in order."""
    return [
        next(iter(o.values.values()))
        for o in observations
        if o.device == MODULE_EURID and o.entity == entity
    ]


async def wait_for(condition: Callable[[], bool], timeout: float = 1.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not met in time"
        await asyncio.sleep(0.01)


# --- losing the connection and reconnecting --------------------------------------------------


async def test_lost_connection_is_reported_and_restored(module, gateway, observations):
    await settle()
    module.unplug()
    assert not gateway.is_connected

    await wait_for(lambda: gateway.is_connected)

    assert reported(observations, "connection_status") == [
        "connected",
        "disconnected",
        "reconnecting",
        "connected",
    ]
    assert module.connection_attempts == 2


async def test_telegrams_are_decoded_after_a_reconnect(module, gateway, observations):
    gateway.add_device(address=SENSOR, device_type=DeviceType.generic(EEP("A5-02-05")))
    module.unplug()
    await wait_for(lambda: gateway.is_connected)

    module.receive(ERP1Telegram(RORG.RORG_4BS, bytes([0, 0, 0x80, 0x08]), SENSOR))
    await settle()

    assert any(
        o.device == SENSOR and Observable.TEMPERATURE in o.values for o in observations
    )


async def test_reconnect_retries_less_and_less_often_until_the_port_is_back(
    module, gateway
):
    """The wait doubles after each attempt (here 0.01 s, 0.02 s, 0.04 s, ...)."""
    module.port_available = False
    module.unplug()

    await asyncio.sleep(0.2)
    attempts = module.connection_attempts - 1
    assert 3 <= attempts <= 5  # attempts at about 0.01, 0.03, 0.07 and 0.15 s
    assert not gateway.is_connected

    module.port_available = True
    await wait_for(lambda: gateway.is_connected)


async def test_reconnect_retries_if_the_module_does_not_answer(module, gateway):
    """A port that opens but has no module behind it does not count as reconnected."""
    module.unanswered_commands.add(CommonCommandCode.CO_RD_IDBASE)
    module.unplug()
    await wait_for(lambda: module.connection_attempts >= 2)
    await asyncio.sleep(0.01)
    assert not gateway.is_connected

    module.unanswered_commands.clear()
    await wait_for(lambda: gateway.is_connected, timeout=2.0)


async def test_reconnect_to_another_module_reads_its_base_id(module, gateway, caplog):
    other_base_id = BaseAddress("FF:A0:00:00")
    module.base_id = other_base_id
    module.unplug()
    await wait_for(lambda: gateway.is_connected)

    assert gateway.base_id == other_base_id
    assert "another base ID than before" in caplog.text


async def test_lost_connection_without_auto_reconnect_is_only_reported(module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    await settle()

    module.unplug()
    await asyncio.sleep(0.05)

    assert reported(observations, "connection_status") == ["connected", "disconnected"]
    assert module.connection_attempts == 1
    await gateway.stop()


async def test_learning_ends_when_the_connection_is_lost(module, gateway, observations):
    await gateway.start_learning(timeout=30)

    module.unplug()
    await settle()

    assert reported(observations, "learning_active")[-1] is False


# --- stopping -------------------------------------------------------------------------------


async def test_stop_ends_reconnecting(module, gateway):
    module.port_available = False
    module.unplug()
    await asyncio.sleep(0.02)

    await gateway.stop()
    attempts = module.connection_attempts
    await asyncio.sleep(0.1)

    assert module.connection_attempts == attempts
    assert not gateway.is_connected


async def test_closing_the_port_on_stop_does_not_reconnect(module, gateway):
    await gateway.stop()
    assert module.closed

    module.unplug(None)  # the transport reports the closed port
    await asyncio.sleep(0.05)

    assert module.connection_attempts == 1


async def test_stop_ends_a_send_without_a_response(module, gateway):
    """The sender gets no response, as on a timeout, instead of being cancelled itself."""
    module.write = lambda data: None  # the module answers nothing
    send = asyncio.create_task(
        gateway.send_esp3_packet(
            ESP3Packet(
                ESP3PacketType.RADIO_ERP1, bytes.fromhex("a502000108ff80000100"), b""
            )
        )
    )
    await asyncio.sleep(0.01)

    start = time.monotonic()
    await gateway.stop()

    assert time.monotonic() - start < 0.3
    assert not send.cancelled()
    assert send.result().response is None


# --- starting -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "command", [CommonCommandCode.CO_RD_IDBASE, CommonCommandCode.CO_RD_VERSION]
)
async def test_start_closes_the_port_if_the_module_does_not_answer(module, command):
    module.unanswered_commands.add(command)
    gateway = Gateway("/dev/null")

    with pytest.raises(ConnectionError):
        await gateway.start(auto_reconnect=False)

    assert module.closed
    assert not gateway.is_connected


async def test_start_with_a_description_that_is_not_ascii(module):
    module.app_description = b"GATEWAY\xffCTRL"
    gateway = Gateway("/dev/null")

    await gateway.start(auto_reconnect=False)
    try:
        assert gateway.is_connected
        assert gateway.version_info.app_description == "GATEWAY�CTRL"
    finally:
        await gateway.stop()
