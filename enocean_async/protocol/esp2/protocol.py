"""Asynchronous EnOcean Serial Protocol Version 2 (ESP2) implementation."""

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...gateway import Gateway

import serialx

from ..esp3.packet import ESP3Packet
from .packet import (
    HEADER_LENGTH,
    SYNC_BYTES,
    ESP2HeaderSequence,
    ESP2Packet,
    packet_length,
)


class EnOceanSerialProtocol2(asyncio.Protocol):
    """
    Minimal asynchronous EnOcean Serial Protocol Version 2 (ESP2).
    - Parses ESP2 frames
    - Translates received radio telegrams and answers of the module into ESP3 packets and emits
      them, so the gateway processes them exactly like packets coming from an ESP3 module
    - Translates ESP3 packets to be sent into ESP2 frames
    """

    def __init__(self, gateway: "Gateway"):
        self.__buffer = bytearray()
        self.__gateway: "Gateway" = gateway
        self.__logger = logging.getLogger(__name__)

    def connection_made(self, transport: serialx.SerialTransport) -> None:
        self.__gateway.connection_made()

    def data_received(self, data: bytes) -> None:
        """Process the internal buffer to extract complete ESP2 packets and emit them."""
        self.__buffer.extend(data)

        while True:
            # find sync bytes
            sync_index = self.__buffer.find(SYNC_BYTES)
            if sync_index < 0:
                # keep a trailing first sync byte; its second half may arrive with the next chunk
                keep = 1 if self.__buffer.endswith(SYNC_BYTES[:1]) else 0
                del self.__buffer[: len(self.__buffer) - keep]
                return

            # drop garbage before sync
            if sync_index > 0:
                del self.__buffer[:sync_index]

            if len(self.__buffer) < HEADER_LENGTH:
                return

            # the packet says how long it is: a module passes telegrams with other data
            # lengths than four in packets of their own length
            try:
                length = packet_length(self.__buffer)
            except ValueError as e:
                self.__logger.debug(f"Invalid ESP2 packet ({e}); skipping byte.")
                del self.__buffer[:1]
                continue

            if len(self.__buffer) < length:
                # a complete packet further on is taken to show that no packet starts here:
                # without this, the start of a broken packet would hold back the packet behind
                # it. A packet still arriving whose data holds a complete packet is lost to
                # it; that takes sync bytes, a fitting length and a matching checksum in the data
                if self.__complete_packet_follows():
                    self.__logger.debug(
                        "Incomplete ESP2 packet before a complete one; skipping byte."
                    )
                    del self.__buffer[:1]
                    continue
                return

            try:
                packet = ESP2Packet.from_bytes(bytes(self.__buffer[:length]))
            except ValueError as e:
                self.__logger.debug(f"Invalid ESP2 packet ({e}); skipping byte.")
                del self.__buffer[:1]
                continue

            # Remove processed bytes
            del self.__buffer[:length]

            self.__process_packet(packet)

    def __complete_packet_follows(self) -> bool:
        """Whether a complete, valid packet starts at a later sync in the buffer."""
        start = self.__buffer.find(SYNC_BYTES, 1)
        while start >= 0:
            candidate = self.__buffer[start:]
            try:
                if len(candidate) >= HEADER_LENGTH:
                    ESP2Packet.from_bytes(bytes(candidate[: packet_length(candidate)]))
                    return True
            except ValueError:
                pass
            start = self.__buffer.find(SYNC_BYTES, start + 1)
        return False

    def serialize(self, packet: ESP3Packet) -> bytes:
        """Serialize an ESP3 packet for an ESP2 module.

        Raises:
            ValueError: If the packet cannot be expressed in ESP2.
        """
        return ESP2Packet.from_esp3(packet).to_bytes()

    def __process_packet(self, packet: ESP2Packet) -> None:
        """Hand a received radio telegram or answer of the module to the gateway as ESP3 packet."""
        if (
            not packet.is_received_radio_telegram
            and packet.header_sequence != ESP2HeaderSequence.RCT
        ):
            self.__logger.debug(
                f"Received ESP2 packet which is neither a received radio telegram nor an answer of the module; ignoring packet: {packet}"
            )
            return

        try:
            esp3_packet = packet.to_esp3()
        except ValueError as e:
            self.__logger.debug(f"Ignoring ESP2 packet {packet}: {e}")
            return

        try:
            self.__gateway.process_esp3_packet(esp3_packet)
        except Exception as e:
            self.__logger.debug(
                f"Failed to process ESP2 packet {packet}: {e}",
                exc_info=True,
            )

    def connection_lost(self, exception: Exception | None) -> None:
        self.__gateway.connection_lost(exception)

    def eof_received(self) -> bool | None:
        pass
