"""A simulated ESP3 module for gateway tests: it stands in for the serial transport."""

import asyncio

import pytest

from enocean_async import EURID, BaseAddress
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.esp3.common_command import CommonCommandCode
from enocean_async.protocol.esp3.packet import ESP3Packet, ESP3PacketType
from enocean_async.protocol.esp3.protocol import EnOceanSerialProtocol3
from enocean_async.protocol.esp3.response import ResponseCode

BASE_ID = BaseAddress("FF:80:12:80")
MODULE_EURID = EURID("05:00:00:01")


class FakeESP3Module:
    """Stands in for the serial transport and answers like an ESP3 module."""

    def __init__(self) -> None:
        self.protocol: EnOceanSerialProtocol3 | None = None
        self.sent_telegrams: list[ERP1Telegram] = []
        self.base_id = BASE_ID
        """The base ID the module reports; set it before the gateway starts."""
        self.low_latency: bool | None = None
        self.radio_response = ResponseCode.OK
        """The return code the module answers a radio telegram with."""
        self.unanswered_commands: set[CommonCommandCode] = set()
        """Common commands the module does not answer."""
        self.port_available = True
        """Whether the serial port can be opened; set it to False to make connecting fail."""
        self.connection_attempts = 0
        self.closed = False
        self.base_id_write_response = ResponseCode.OK
        """The return code the module answers a base ID change (CO_WR_IDBASE) with."""
        self.base_id_writable = True
        """Whether the module takes a new base ID it answers with OK."""
        self.app_description = b"GATEWAYCTRL"
        """The application description the module reports (CO_RD_VERSION), up to 16 bytes."""
        self.radio_response_delay = 0.0
        """Seconds before the module answers a radio telegram."""

    def write(self, data: bytes) -> None:
        data_length = (data[1] << 8) | data[2]
        optional_length = data[3]
        packet = ESP3Packet(
            ESP3PacketType(data[4]),
            data[6 : 6 + data_length],
            data[6 + data_length : 6 + data_length + optional_length],
        )

        if (
            packet.packet_type == ESP3PacketType.COMMON_COMMAND
            and packet.data[0] in self.unanswered_commands
        ):
            return

        answer = bytes([ResponseCode.OK])
        optional = b""
        delay = 0.0
        if packet.packet_type == ESP3PacketType.RADIO_ERP1:
            answer = bytes([self.radio_response])
            delay = self.radio_response_delay
            self.sent_telegrams.append(ERP1Telegram.from_esp3(packet))
        elif packet.data[0] == CommonCommandCode.CO_WR_IDBASE:
            answer = bytes([self.base_id_write_response])
            if self.base_id_write_response == ResponseCode.OK and self.base_id_writable:
                self.base_id = BaseAddress(packet.data[1:5])
        elif packet.data[0] == CommonCommandCode.CO_RD_IDBASE:
            answer += bytes(self.base_id.bytelist)
            optional = b"\x0a"
        elif packet.data[0] == CommonCommandCode.CO_RD_VERSION:
            answer += bytes([2, 11, 1, 0]) + bytes([2, 6, 3, 0])
            answer += bytes(MODULE_EURID.bytelist) + bytes(4)
            answer += self.app_description.ljust(16, b"\x00")

        response = ESP3Packet(ESP3PacketType.RESPONSE, answer, optional)
        loop = asyncio.get_running_loop()
        if delay:
            loop.call_later(delay, self.protocol.data_received, response.to_bytes())
        else:
            loop.call_soon(self.protocol.data_received, response.to_bytes())

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        pass

    def unplug(self, exception: Exception | None = None) -> None:
        """Simulate losing the serial connection, e.g. the module being unplugged."""
        self.protocol.connection_lost(
            exception if exception is not None else OSError("device disconnected")
        )

    def receive(self, telegram: ERP1Telegram) -> None:
        """Simulate a telegram received over the air."""
        self.protocol.data_received(telegram.to_esp3().to_bytes())


def install(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    """Make the gateway connect to a new simulated module instead of a serial port."""
    fake = FakeESP3Module()

    async def create_serial_connection(
        loop, protocol_factory, port, baudrate, low_latency=True
    ):
        fake.connection_attempts += 1
        if not fake.port_available:
            raise OSError(f"could not open port {port}")
        fake.closed = False
        fake.low_latency = low_latency
        fake.protocol = protocol_factory()
        fake.protocol.connection_made(fake)
        return fake, fake.protocol

    monkeypatch.setattr(
        "enocean_async.gateway.serialx.create_serial_connection",
        create_serial_connection,
    )
    return fake


async def settle() -> None:
    """Let the event loop run the callbacks the gateway and its observers schedule."""
    for _ in range(5):
        await asyncio.sleep(0)
