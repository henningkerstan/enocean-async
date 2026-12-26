"""Asynchronous EnOcean Serial Protocol Version 3 (ESP3) implementation."""

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...gateway import Gateway

from .packet import SYNC_BYTE, ESP3Packet, ESP3PacketType, crc8

_MAX_PACKET_LENGTH = 4096
"""The longest ESP3 packet accepted, sync byte to CRC. A header that announces a longer one is taken
for a false sync byte. So the receive buffer holds at most the start of one packet of up to this
length, besides the bytes of the chunk being parsed."""


class EnOceanSerialProtocol3(asyncio.Protocol):
    """
    Minimal asynchronous EnOcean Serial Protocol Version 3 (ESP3).
    - Parses ESP3 frames
    - Emits raw ESP3 packets
    """

    def __init__(self, gateway: "Gateway") -> None:
        self.__buffer = bytearray()
        self.__gateway: "Gateway" = gateway
        self.__logger = logging.getLogger(__name__)

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.__gateway.connection_made()

    def data_received(self, data: bytes) -> None:
        """Process the internal buffer to extract complete ESP3 packets and emit them."""
        self.__buffer.extend(data)

        while True:
            # find sync byte
            try:
                sync_index = self.__buffer.index(SYNC_BYTE)
            except ValueError:
                self.__buffer.clear()
                return

            # drop garbage before sync
            if sync_index > 0:
                del self.__buffer[:sync_index]

            # need at least sync + header + header CRC
            if len(self.__buffer) < 6:
                return

            # validate header CRC before trusting the lengths in the header; for a false sync byte,
            # waiting for the announced length would hold back the packets that follow it
            header = self.__buffer[1:5]
            if self.__buffer[5] != crc8(header):
                self.__logger.debug("ESP3 header CRC mismatch; skipping byte.")
                del self.__buffer[:1]
                continue

            data_len = (header[0] << 8) | header[1]
            opt_len = header[2]
            packet_type = header[3]

            total_len = 1 + 4 + 1 + data_len + opt_len + 1
            if total_len > _MAX_PACKET_LENGTH:
                # no module sends such a packet: a false sync byte whose header CRC matched by chance
                self.__logger.debug(
                    f"ESP3 header announces {total_len} bytes; skipping byte."
                )
                del self.__buffer[:1]
                continue
            if len(self.__buffer) < total_len:
                return

            # extract data + optional
            data_start = 6
            data_end = data_start + data_len
            opt_end = data_end + opt_len

            data = bytes(self.__buffer[data_start:data_end])
            optional = bytes(self.__buffer[data_end:opt_end])

            # validate data CRC
            if self.__buffer[opt_end] != crc8(data + optional):
                self.__logger.debug("ESP3 data CRC mismatch; skipping byte.")
                del self.__buffer[:1]
                continue

            try:
                # create ESP3Packet and process it
                pkt = ESP3Packet(ESP3PacketType(packet_type), data, optional)
                self.__gateway.process_esp3_packet(pkt)
            except Exception as e:
                self.__logger.debug(
                    f"Failed to process ESP3 packet (type=0x{packet_type:02X}): {e}",
                    exc_info=True,
                )
                continue
            finally:
                # Remove processed bytes
                del self.__buffer[:total_len]

    def serialize(self, packet: ESP3Packet) -> bytes:
        """Serialize an ESP3 packet for an ESP3 module."""
        return packet.to_bytes()

    def connection_lost(self, exception: Exception | None) -> None:
        self.__gateway.connection_lost(exception)

    def eof_received(self) -> bool | None:
        pass
