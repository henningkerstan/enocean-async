"""Tests for modules reachable over the network: the port is a URL that serialx opens."""

import asyncio
from collections.abc import AsyncIterator
import logging

from fake_esp3 import BASE_ID, MODULE_EURID, FakeESP3Module
import pytest

from enocean_async import EURID, Gateway, SerialProtocol, detect_serial_protocol
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENSOR = EURID("01:23:45:67")
SECRET = "c2VjcmV0LWtleS1vZi10aGUtZXNwaG9tZS1kZXZpY2U="


class _NetworkModule(asyncio.Protocol):
    """A module behind a raw TCP bridge (as ser2net), answering like the simulated ESP3 module."""

    def __init__(self) -> None:
        self.transport: asyncio.Transport | None = None
        self.buffer = b""
        self.fake = FakeESP3Module()
        # the fake hands its answers to its protocol's data_received(); here they go over TCP
        self.fake.protocol = self._Answers(self)  # type: ignore[assignment]

    class _Answers:
        def __init__(self, module: "_NetworkModule") -> None:
            self.module = module

        def data_received(self, data: bytes) -> None:
            self.module.send(data)

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def data_received(self, data: bytes) -> None:
        """Bytes from the gateway: split them into ESP3 frames for the fake."""
        self.buffer += data
        while len(self.buffer) >= 6:
            length = 7 + ((self.buffer[1] << 8) | self.buffer[2]) + self.buffer[3]
            if len(self.buffer) < length:
                break
            frame, self.buffer = self.buffer[:length], self.buffer[length:]
            self.fake.write(frame)

    def send(self, data: bytes) -> None:
        """Bytes to the gateway."""
        assert self.transport is not None
        self.transport.write(data)


@pytest.fixture
async def network_module() -> AsyncIterator[tuple[list[_NetworkModule], int]]:
    """A module on a local TCP port: yields the modules of the connections made, and the port."""
    modules: list[_NetworkModule] = []

    def factory() -> _NetworkModule:
        modules.append(_NetworkModule())
        return modules[-1]

    server = await asyncio.get_running_loop().create_server(factory, "127.0.0.1", 0)
    try:
        yield modules, server.sockets[0].getsockname()[1]
    finally:
        server.close()
        await server.wait_closed()


async def test_gateway_works_with_a_module_behind_a_socket_url(network_module):
    modules, port = network_module
    gateway = Gateway(f"socket://127.0.0.1:{port}")
    received: list[ERP1Telegram] = []
    gateway.add_erp1_received_callback(received.append)

    await gateway.start(auto_reconnect=False)
    try:
        assert gateway.base_id == BASE_ID
        assert gateway.eurid == MODULE_EURID

        telegram = ERP1Telegram(RORG.RORG_RPS, bytes([0x30]), SENSOR, 0x30)
        modules[0].send(telegram.to_esp3().to_bytes())
        async with asyncio.timeout(1):
            while not received:
                await asyncio.sleep(0.01)
        assert received[0].sender == SENSOR
    finally:
        await gateway.stop()


async def test_serial_protocol_is_detected_through_a_socket_url(network_module):
    _, port = network_module

    detected = await detect_serial_protocol(f"socket://127.0.0.1:{port}")

    assert detected is SerialProtocol.ESP3


# --- secrets in the URL ------------------------------------------------------------------


@pytest.fixture
def unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Opening any port fails, as when the network module cannot be reached."""

    async def create_serial_connection(*args, **kwargs):
        raise OSError("connection refused")

    for module in ("enocean_async.gateway", "enocean_async.protocol.detection"):
        monkeypatch.setattr(
            f"{module}.serialx.create_serial_connection", create_serial_connection
        )


async def test_key_in_the_url_is_neither_logged_nor_in_the_exception(
    unreachable, caplog: pytest.LogCaptureFixture
):
    with caplog.at_level(logging.DEBUG, logger="enocean_async"):
        gateway = Gateway(f"esphome://192.0.2.1?port_name=EnOcean&key={SECRET}")
        with pytest.raises(ConnectionError) as error:
            await gateway.start(auto_reconnect=False)

    assert SECRET not in caplog.text
    assert SECRET not in str(error.value)
    # the rest of the URL is kept, to tell which module failed
    assert "esphome://192.0.2.1?port_name=EnOcean&key=REDACTED" in str(error.value)


async def test_key_in_the_url_is_not_logged_by_the_detection(
    unreachable, caplog: pytest.LogCaptureFixture
):
    url = f"esphome://192.0.2.1?noise_psk={SECRET}&password={SECRET}"
    with caplog.at_level(logging.DEBUG, logger="enocean_async"):
        detected = await detect_serial_protocol(url)

    assert detected is None
    assert "192.0.2.1" in caplog.text
    assert SECRET not in caplog.text
