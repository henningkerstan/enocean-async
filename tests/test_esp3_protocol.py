"""Framing of ESP3 packets from the serial byte stream."""

import pytest

from enocean_async.protocol.esp3.packet import ESP3Packet, ESP3PacketType, crc8
from enocean_async.protocol.esp3.protocol import EnOceanSerialProtocol3


class Receiver:
    """Stands in for the gateway and collects the packets the parser emits."""

    def __init__(self) -> None:
        self.packets: list[ESP3Packet] = []

    def process_esp3_packet(self, packet: ESP3Packet) -> None:
        self.packets.append(packet)


def radio_packet(n: int) -> ESP3Packet:
    """A RADIO_ERP1 packet (RPS telegram) whose data byte is n."""
    data = bytes([0xF6, n, 0x01, 0x02, 0x03, 0x04, 0x30])
    optional = bytes.fromhex("01FFFFFFFF2D00")
    return ESP3Packet(ESP3PacketType.RADIO_ERP1, data, optional)


PACKETS = [radio_packet(n) for n in range(3)]
STREAM = b"".join(p.to_bytes() for p in PACKETS)


@pytest.fixture
def receiver() -> Receiver:
    return Receiver()


@pytest.fixture
def parser(receiver: Receiver) -> EnOceanSerialProtocol3:
    return EnOceanSerialProtocol3(receiver)  # type: ignore[arg-type]


def received_data(receiver: Receiver) -> list[bytes]:
    return [p.data for p in receiver.packets]


def test_packets_in_one_chunk(parser, receiver):
    parser.data_received(STREAM)

    assert received_data(receiver) == [p.data for p in PACKETS]
    assert receiver.packets[0].optional == PACKETS[0].optional
    assert receiver.packets[0].packet_type == ESP3PacketType.RADIO_ERP1


def test_packets_arriving_byte_by_byte(parser, receiver):
    for byte in STREAM:
        parser.data_received(bytes([byte]))

    assert received_data(receiver) == [p.data for p in PACKETS]


def test_garbage_before_a_packet_is_skipped(parser, receiver):
    parser.data_received(b"\x00\x12\x34" + STREAM)

    assert received_data(receiver) == [p.data for p in PACKETS]


@pytest.mark.parametrize("chunk_size", [1, 7, len(STREAM) + 6])
def test_false_sync_byte_does_not_hold_back_the_following_packets(
    parser, receiver, chunk_size
):
    """A 0x55 in noise whose 'header' announces a long packet but has a wrong header CRC."""
    stream = b"\x55\xff\xff\x00\x01\x00" + STREAM
    for i in range(0, len(stream), chunk_size):
        parser.data_received(stream[i : i + chunk_size])

    assert received_data(receiver) == [p.data for p in PACKETS]


@pytest.mark.parametrize("chunk_size", [1, len(STREAM) + 2])
def test_sync_byte_within_the_header_of_a_false_sync_byte_is_found(
    parser, receiver, chunk_size
):
    """The real sync byte is the third byte after a false one, i.e. part of its 'header'."""
    stream = b"\x55\x3a" + STREAM
    for i in range(0, len(stream), chunk_size):
        parser.data_received(stream[i : i + chunk_size])

    assert received_data(receiver) == [p.data for p in PACKETS]


def test_packet_with_wrong_data_crc_is_dropped(parser, receiver):
    corrupted = bytearray(PACKETS[0].to_bytes())
    corrupted[-1] ^= 0xFF  # data CRC

    parser.data_received(bytes(corrupted) + PACKETS[1].to_bytes())

    assert received_data(receiver) == [PACKETS[1].data]


def test_a_large_chunk_is_parsed_whole(parser, receiver):
    """A network module can pass the bytes of a stall at once, far more than one packet."""
    packets = [radio_packet(n % 256) for n in range(400)]

    parser.data_received(b"".join(p.to_bytes() for p in packets))

    assert received_data(receiver) == [p.data for p in packets]


@pytest.mark.parametrize("chunk_size", [1, 64, 10_000])
def test_false_sync_byte_with_a_valid_header_crc_does_not_hold_back_packets(
    parser, receiver, chunk_size
):
    """A 0x55 whose header CRC matches by chance and announces 65535 data bytes."""
    header = bytes([0xFF, 0xFF, 0x00, 0x01])
    stream = b"\x55" + header + bytes([crc8(header)]) + STREAM
    for i in range(0, len(stream), chunk_size):
        parser.data_received(stream[i : i + chunk_size])

    assert received_data(receiver) == [p.data for p in PACKETS]
