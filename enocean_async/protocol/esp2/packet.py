"""EnOcean Serial Protocol Version 2 (ESP2) packet structure.

ESP2 is the serial protocol of the first EnOcean transceiver generation. It is still spoken by
some gateways, for example the Eltako FAM-USB. A packet is 14 bytes long:

    SYNC (0xA5 0x5A) | H_SEQ/LENGTH | ORG | DATA_BYTE3..0 | ID_BYTE3..0 | STATUS | CHECKSUM

- H_SEQ (upper 3 bits) tells the direction and kind of the packet, LENGTH (lower 5 bits) is the
  number of bytes that follow: 11.
- 1-byte telegrams (RPS, 1BS) carry their payload in DATA_BYTE3; the remaining data bytes are 0.
- CHECKSUM is the least significant byte of the sum of all bytes between SYNC and CHECKSUM.

Commands to the module and its answers use the same frame; the nine bytes after ORG then carry
the command or answer data instead of data bytes, ID and status.

ESP2 has no ORG for telegram types such as VLD and UTE. A module can still pass a received
telegram of such a type: the Eltako FAM-USB hands over a VLD, UTE or SIGNAL telegram with the
RORG of the telegram in place of the ORG, all its data bytes, and a LENGTH that counts them,
e.g. 16 for the 9 data bytes of

    A5 5A | 10 | D2 | 9F 95 00 2B CC 2B 12 70 60 | 01 23 45 67 | 80 | 6A

This module also translates between ESP2 packets and ESP3 packets, so that everything above the
serial layer can keep working with ESP3 packets only.

ESP2 is specified in the serial interface chapter of the EnOcean TCM 300 / TCM 320 user manual.
"""

from dataclasses import dataclass
from enum import IntEnum

from ..erp1.rorg import RORG
from ..esp3.common_command import CommonCommandCode
from ..esp3.packet import ESP3Packet, ESP3PacketType
from ..esp3.response import ResponseCode

SYNC_BYTES = b"\xa5\x5a"

PACKET_LENGTH = 14
"""Total length of an ESP2 packet with four data bytes, including sync bytes and checksum."""

BODY_LENGTH = 11
"""Value of the LENGTH field of such a packet: number of bytes following the H_SEQ/LENGTH byte."""

HEADER_LENGTH = 3
"""The sync bytes and the H_SEQ/LENGTH byte: what tells how long a packet is."""

FRAME_OVERHEAD = BODY_LENGTH - 4
"""What the LENGTH field counts beside the data bytes: ORG, ID, status and checksum."""

MAX_DATA_LENGTH = 14
"""The most data bytes a radio telegram (ERP1) has."""


class ESP2HeaderSequence(IntEnum):
    """Direction and kind of an ESP2 packet (H_SEQ, upper 3 bits of the third byte)."""

    RRT = 0
    """Receive radio telegram: a telegram received over the air from a transmitter the module has not learned (module -> host)."""

    RRT_KNOWN_ID = 1
    """Receive radio telegram from a transmitter the module has learned (module -> host)."""

    RRT_ID_LEARNED = 2
    """Receive radio telegram which made the module learn its transmitter (module -> host)."""

    TRT = 3
    """Transmit radio telegram: a telegram to be sent over the air (host -> module)."""

    RCT = 4
    """Receive command telegram: an answer of the module to the host (module -> host)."""

    TCT = 5
    """Transmit command telegram: a command for the module itself (host -> module)."""

    RRT_ID_DELETED = 6
    """Receive radio telegram which made the module delete its transmitter (module -> host)."""


RECEIVED_RADIO_TELEGRAM = frozenset(
    {
        ESP2HeaderSequence.RRT,
        ESP2HeaderSequence.RRT_KNOWN_ID,
        ESP2HeaderSequence.RRT_ID_LEARNED,
        ESP2HeaderSequence.RRT_ID_DELETED,
    }
)
"""All header sequences which mark a telegram received over the air."""


class ESP2ORG(IntEnum):
    """Radio telegram types as numbered by ESP2."""

    ORG_RPS = 0x05
    ORG_1BS = 0x06
    ORG_4BS = 0x07


class ESP2CommandCode(IntEnum):
    """Commands for the module (ORG byte of a TCT packet)."""

    RD_SW_VER = 0x4B
    """Read the software version of the module"""

    RD_IDBASE = 0x58
    """Read ID range base address"""


class ESP2MessageCode(IntEnum):
    """Answers of the module (ORG byte of an RCT packet)."""

    ERR_SYNTAX_H_SEQ = 0x08
    """Syntax error: unknown header sequence"""

    ERR_SYNTAX_LENGTH = 0x09
    """Syntax error: wrong length"""

    ERR_SYNTAX_CHKSUM = 0x0A
    """Syntax error: wrong checksum"""

    ERR_SYNTAX_ORG = 0x0B
    """Syntax error: unknown ORG"""

    ERR = 0x19
    """The command could not be executed"""

    ERR_IDRANGE = 0x1A
    """The base ID to be set is outside the allowed range"""

    ERR_TX_IDRANGE = 0x22
    """The sender of a transmit request is a base address outside the ID range of the module"""

    OK = 0x58
    """The command or transmit request was accepted"""

    INF_RX_SENSITIVITY = 0x88
    """Receiver sensitivity"""

    INF_SW_VER = 0x8C
    """Software version: 4 bytes application version followed by 4 bytes API version"""

    INF_IDBASE = 0x98
    """ID range base address in the first 4 data bytes"""


_ORG_TO_RORG: dict[int, RORG] = {
    ESP2ORG.ORG_RPS: RORG.RORG_RPS,
    ESP2ORG.ORG_1BS: RORG.RORG_1BS,
    ESP2ORG.ORG_4BS: RORG.RORG_4BS,
}

_RORG_TO_ORG: dict[int, ESP2ORG] = {
    rorg: ESP2ORG(org) for org, rorg in _ORG_TO_RORG.items()
}

_PASSED_RORGS: frozenset[int] = frozenset(
    {RORG.RORG_VLD, RORG.RORG_UTE, RORG.RORG_SIGNAL}
)
"""Telegram types ESP2 has no ORG for and which a module was seen to pass (the Eltako FAM-USB),
with the RORG in place of the ORG."""

_PAYLOAD_LENGTH: dict[int, int] = {
    ESP2ORG.ORG_RPS: 1,
    ESP2ORG.ORG_1BS: 1,
    ESP2ORG.ORG_4BS: 4,
}

_COMMON_COMMAND_TO_ESP2: dict[int, ESP2CommandCode] = {
    CommonCommandCode.CO_RD_IDBASE: ESP2CommandCode.RD_IDBASE,
    CommonCommandCode.CO_RD_VERSION: ESP2CommandCode.RD_SW_VER,
}


def checksum(body: bytes) -> int:
    """Calculate the ESP2 checksum: the least significant byte of the sum of all body bytes."""
    return sum(body) & 0xFF


def packet_length(header: bytes | bytearray) -> int:
    """Return the total length of the packet which starts with the given bytes.

    Args:
        header: At least the sync bytes and the H_SEQ/LENGTH byte.

    Raises:
        ValueError: If the LENGTH field cannot be that of a packet: a packet has 1 to 14 data bytes.
    """
    length = header[2] & 0x1F
    if not FRAME_OVERHEAD < length <= FRAME_OVERHEAD + MAX_DATA_LENGTH:
        raise ValueError(f"Unexpected ESP2 length field: {length}")
    return HEADER_LENGTH + length


@dataclass
class ESP2Packet:
    """
    Represents a raw ESP2 packet.

    This class does NOT interpret radio payloads.
    It only stores the ESP2 structure:
      - header sequence (H_SEQ)
      - ORG
      - the four data bytes (DATA_BYTE3..0); a received radio telegram of a type ESP2 has
        no ORG for carries as many data bytes as the telegram has
      - the four ID bytes (ID_BYTE3..0)
      - status
    """

    header_sequence: int
    org: int
    data: bytes
    sender: bytes
    status: int = 0x00

    def __post_init__(self) -> None:
        if not 0 <= self.header_sequence <= 7:
            raise ValueError("ESP2 header sequence must be between 0 and 7")
        if len(self.data) != 4 and not (
            self.is_received_radio_telegram and self.org not in _ORG_TO_RORG
        ):
            raise ValueError(f"ESP2 data must be 4 bytes, got {len(self.data)} bytes")
        if not 1 <= len(self.data) <= MAX_DATA_LENGTH:
            raise ValueError(
                f"ESP2 data must be 1 to {MAX_DATA_LENGTH} bytes, got {len(self.data)} bytes"
            )
        if len(self.sender) != 4:
            raise ValueError(f"ESP2 ID must be 4 bytes, got {len(self.sender)} bytes")

    def __repr__(self) -> str:
        return (
            f"ESP2Packet(h_seq={self.header_sequence}, "
            f"org=0x{self.org:02X}, "
            f"data={self.data.hex().upper()}, "
            f"sender={self.sender.hex().upper()}, "
            f"status=0x{self.status:02X})"
        )

    @property
    def body(self) -> bytes:
        """The bytes between the sync bytes and the checksum: 11 with four data bytes."""
        length = len(self.data) + FRAME_OVERHEAD
        return (
            bytes([(self.header_sequence << 5) | length, self.org])
            + self.data
            + self.sender
            + bytes([self.status])
        )

    @property
    def is_received_radio_telegram(self) -> bool:
        """Whether this packet is a telegram received over the air."""
        return self.header_sequence in RECEIVED_RADIO_TELEGRAM

    @property
    def payload(self) -> bytes:
        """The bytes after ORG, 9 with four data bytes; for commands and answers these are not
        data, ID and status."""
        return self.data + self.sender + bytes([self.status])

    @classmethod
    def command(cls, code: ESP2CommandCode) -> "ESP2Packet":
        """Create a command for the module (TCT) which carries no data."""
        return cls(
            header_sequence=ESP2HeaderSequence.TCT,
            org=code,
            data=bytes(4),
            sender=bytes(4),
        )

    def to_bytes(self) -> bytes:
        """Serialize the ESP2Packet to bytes, including sync bytes and checksum."""
        body = self.body
        return SYNC_BYTES + body + bytes([checksum(body)])

    @classmethod
    def from_bytes(cls, raw: bytes) -> "ESP2Packet":
        """Parse exactly one ESP2 packet, including sync bytes and checksum.

        Its LENGTH field says how long it is: 14 bytes, or more or less for a received radio
        telegram with another number of data bytes than four.
        """
        if raw[:2] != SYNC_BYTES:
            raise ValueError("ESP2 packet does not start with the sync bytes")
        if len(raw) < HEADER_LENGTH:
            raise ValueError(f"ESP2 packet is too short: {len(raw)} bytes")
        length = packet_length(raw)
        if len(raw) != length:
            raise ValueError(
                f"ESP2 packet must be {length} bytes, got {len(raw)} bytes"
            )

        body = raw[2:-1]
        if checksum(body) != raw[-1]:
            raise ValueError("ESP2 checksum mismatch")

        return cls(
            header_sequence=body[0] >> 5,
            org=body[1],
            data=bytes(body[2:-5]),
            sender=bytes(body[-5:-1]),
            status=body[-1],
        )

    def to_esp3(self) -> ESP3Packet:
        """Translate this packet into the equivalent ESP3 packet.

        - A radio telegram (RRT, TRT) becomes a RADIO_ERP1 packet. ESP2 carries neither signal
          strength nor a destination address, so the resulting packet has no optional data.
          A received telegram of a type ESP2 has no ORG for, which the module passed with its
          RORG, keeps that RORG and all its data bytes.
        - An answer of the module (RCT) becomes a RESPONSE packet. An answer this library does
          not know is reported with return code ERROR.
        """
        if self.header_sequence == ESP2HeaderSequence.RCT:
            return self.__answer_to_esp3()

        if (
            not self.is_received_radio_telegram
            and self.header_sequence != ESP2HeaderSequence.TRT
        ):
            raise ValueError(
                f"ESP2 packet with H_SEQ {self.header_sequence} has no ESP3 equivalent"
            )

        rorg = _ORG_TO_RORG.get(self.org)
        if rorg is not None:
            payload = self.data[: _PAYLOAD_LENGTH[self.org]]
        elif self.is_received_radio_telegram and self.org in _PASSED_RORGS:
            rorg, payload = RORG(self.org), self.data
        else:
            raise ValueError(f"Unsupported ESP2 ORG: 0x{self.org:02X}")

        return ESP3Packet(
            packet_type=ESP3PacketType.RADIO_ERP1,
            data=bytes([rorg]) + payload + self.sender + bytes([self.status]),
            optional=b"",
        )

    def __answer_to_esp3(self) -> ESP3Packet:
        """Translate an answer of the module (RCT) into an ESP3 RESPONSE packet."""
        match self.org:
            case ESP2MessageCode.OK:
                data = bytes([ResponseCode.OK])
            case ESP2MessageCode.INF_IDBASE:
                data = bytes([ResponseCode.OK]) + self.payload[:4]
            case ESP2MessageCode.INF_SW_VER:
                data = bytes([ResponseCode.OK]) + self.payload[:8]
            case _:
                data = bytes([ResponseCode.ERROR])

        return ESP3Packet(packet_type=ESP3PacketType.RESPONSE, data=data, optional=b"")

    @classmethod
    def from_esp3(cls, packet: ESP3Packet) -> "ESP2Packet":
        """Translate an ESP3 packet from the host into the ESP2 packet to be sent to the module.

        - A RADIO_ERP1 packet becomes a transmit request (TRT). ESP2 can only carry RPS, 1BS and
          4BS telegrams. Optional data (destination address, signal strength, security level)
          has no ESP2 equivalent and is dropped.
        - A COMMON_COMMAND packet becomes a command (TCT), if ESP2 has an equivalent command.

        Raises:
            ValueError: If the packet cannot be expressed in ESP2.
        """
        if packet.packet_type == ESP3PacketType.COMMON_COMMAND:
            code = _COMMON_COMMAND_TO_ESP2.get(packet.data[0]) if packet.data else None
            if code is None:
                raise ValueError(
                    f"ESP3 common command {packet.data.hex().upper()} has no ESP2 equivalent"
                )
            return cls.command(code)

        if packet.packet_type != ESP3PacketType.RADIO_ERP1:
            raise ValueError(
                f"ESP3 packet of type {packet.packet_type.name} cannot be sent via ESP2"
            )
        if len(packet.data) < 6:
            raise ValueError(f"ERP1 telegram too short: {len(packet.data)} bytes")

        org = _RORG_TO_ORG.get(packet.data[0])
        if org is None:
            raise ValueError(
                f"RORG 0x{packet.data[0]:02X} cannot be sent via ESP2 (only RPS, 1BS and 4BS)"
            )

        payload = packet.data[1:-5]
        if len(payload) != _PAYLOAD_LENGTH[org]:
            raise ValueError(
                f"{org.name[4:]} telegram data must be {_PAYLOAD_LENGTH[org]} byte(s), got {len(payload)} bytes"
            )

        return cls(
            header_sequence=ESP2HeaderSequence.TRT,
            org=org,
            data=payload.ljust(4, b"\x00"),
            sender=packet.data[-5:-1],
            status=packet.data[-1],
        )
