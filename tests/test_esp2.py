"""Tests for the ESP2 packet structure, its ESP3 translation and the ESP2 serial protocol."""

import logging

import pytest

from enocean_async import EEP
from enocean_async.address import EURID, BaseAddress
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.erp1.ute import UTEMessage
from enocean_async.protocol.esp2.packet import (
    ESP2ORG,
    ESP2CommandCode,
    ESP2HeaderSequence,
    ESP2MessageCode,
    ESP2Packet,
    checksum,
    packet_length,
)
from enocean_async.protocol.esp2.protocol import EnOceanSerialProtocol2
from enocean_async.protocol.esp3.common_command import CommonCommandTelegram
from enocean_async.protocol.esp3.packet import ESP3Packet, ESP3PacketType
from enocean_async.protocol.esp3.response import ResponseCode, ResponseTelegram

SENDER = bytes.fromhex("01234567")

# A rocker press as an ESP2 module delivers it: RPS, DATA_BYTE3 = 0x70, status 0x30.
RPS_PRESS = bytes.fromhex("a55a0b05700000000123456730" + "80")
RPS_RELEASE = bytes.fromhex("a55a0b05000000000123456720" + "00")


def make_packet(org: int, data: bytes, status: int = 0x00) -> ESP2Packet:
    return ESP2Packet(ESP2HeaderSequence.RRT, org, data, SENDER, status)


class FakeGateway:
    """Collects what the serial protocol hands to the gateway."""

    def __init__(self) -> None:
        self.packets: list[ESP3Packet] = []
        self.connected = False
        self.lost: list[Exception | None] = []

    def connection_made(self) -> None:
        self.connected = True

    def connection_lost(self, exception: Exception | None) -> None:
        self.lost.append(exception)

    def process_esp3_packet(self, packet: ESP3Packet) -> None:
        self.packets.append(packet)


@pytest.fixture
def gateway() -> FakeGateway:
    return FakeGateway()


@pytest.fixture
def protocol(gateway: FakeGateway) -> EnOceanSerialProtocol2:
    return EnOceanSerialProtocol2(gateway)


# ---------------------------------------------------------------------------
# ESP2Packet
# ---------------------------------------------------------------------------


def test_checksum_is_low_byte_of_sum():
    assert checksum(bytes([0x01, 0x02, 0x03])) == 0x06
    assert checksum(bytes([0xFF, 0xFF, 0x03])) == 0x01


def test_from_bytes_parses_known_packet():
    packet = ESP2Packet.from_bytes(RPS_PRESS)

    assert packet.header_sequence == ESP2HeaderSequence.RRT
    assert packet.org == ESP2ORG.ORG_RPS
    assert packet.data == bytes.fromhex("70000000")
    assert packet.sender == SENDER
    assert packet.status == 0x30


def test_to_bytes_round_trip():
    assert ESP2Packet.from_bytes(RPS_PRESS).to_bytes() == RPS_PRESS
    assert ESP2Packet.from_bytes(RPS_RELEASE).to_bytes() == RPS_RELEASE


def test_from_bytes_rejects_wrong_length():
    with pytest.raises(ValueError):
        ESP2Packet.from_bytes(RPS_PRESS[:-1])


def test_from_bytes_rejects_missing_sync():
    with pytest.raises(ValueError):
        ESP2Packet.from_bytes(b"\x00" + RPS_PRESS[1:])


def test_from_bytes_rejects_bad_checksum():
    corrupted = RPS_PRESS[:-1] + bytes([RPS_PRESS[-1] ^ 0x01])
    with pytest.raises(ValueError):
        ESP2Packet.from_bytes(corrupted)


def test_from_bytes_rejects_unexpected_length_field():
    body = bytes([0x0A]) + RPS_PRESS[3:13]
    with pytest.raises(ValueError):
        ESP2Packet.from_bytes(RPS_PRESS[:2] + body + bytes([checksum(body)]))


def test_constructor_rejects_wrong_field_sizes():
    with pytest.raises(ValueError):
        ESP2Packet(ESP2HeaderSequence.RRT, ESP2ORG.ORG_RPS, b"\x70", SENDER)
    with pytest.raises(ValueError):
        ESP2Packet(ESP2HeaderSequence.RRT, ESP2ORG.ORG_RPS, bytes(4), SENDER[:3])


# ---------------------------------------------------------------------------
# ESP2 -> ESP3
# ---------------------------------------------------------------------------


def test_rps_translates_to_erp1():
    erp1 = ERP1Telegram.from_esp3(ESP2Packet.from_bytes(RPS_PRESS).to_esp3())

    assert erp1.rorg == RORG.RORG_RPS
    assert erp1.telegram_data == b"\x70"
    assert erp1.sender == EURID("01:23:45:67")
    assert erp1.status == 0x30
    assert erp1.rssi is None
    assert erp1.destination is None


def test_1bs_translates_to_erp1():
    packet = make_packet(ESP2ORG.ORG_1BS, bytes.fromhex("09000000"))
    erp1 = ERP1Telegram.from_esp3(packet.to_esp3())

    assert erp1.rorg == RORG.RORG_1BS
    assert erp1.telegram_data == b"\x09"


def test_4bs_translates_to_erp1():
    packet = make_packet(ESP2ORG.ORG_4BS, bytes.fromhex("02640009"))
    erp1 = ERP1Telegram.from_esp3(packet.to_esp3())

    assert erp1.rorg == RORG.RORG_4BS
    assert erp1.telegram_data == bytes.fromhex("02640009")


@pytest.mark.parametrize(
    "header_sequence",
    [
        ESP2HeaderSequence.RRT,
        ESP2HeaderSequence.RRT_KNOWN_ID,
        ESP2HeaderSequence.RRT_ID_LEARNED,
        ESP2HeaderSequence.RRT_ID_DELETED,
    ],
)
def test_every_kind_of_received_radio_telegram_translates(header_sequence):
    packet = ESP2Packet(header_sequence, ESP2ORG.ORG_RPS, b"\x70\x00\x00\x00", SENDER)

    assert packet.is_received_radio_telegram
    assert ERP1Telegram.from_esp3(packet.to_esp3()).rorg == RORG.RORG_RPS


def test_unsupported_org_is_not_translated():
    with pytest.raises(ValueError):
        make_packet(0x0A, bytes(4)).to_esp3()


def test_command_packet_is_not_translated():
    with pytest.raises(ValueError):
        ESP2Packet.command(ESP2CommandCode.RD_IDBASE).to_esp3()


# ---------------------------------------------------------------------------
# Answers of the module -> ESP3 RESPONSE
# ---------------------------------------------------------------------------


def make_answer(code: int, payload: bytes = b"") -> ESP2Packet:
    payload = payload.ljust(9, b"\x00")
    return ESP2Packet(
        ESP2HeaderSequence.RCT, code, payload[:4], payload[4:8], payload[8]
    )


def test_ok_answer_translates_to_ok_response():
    response = ResponseTelegram.from_esp3_packet(
        make_answer(ESP2MessageCode.OK).to_esp3()
    )

    assert response.return_code == ResponseCode.OK
    assert response.response_data == b""


def test_base_id_answer_translates_to_response_with_base_id():
    # the answer of an ESP2 module to RD_IDBASE
    packet = ESP2Packet.from_bytes(bytes.fromhex("a55a8b98ff8012800000000000" + "34"))
    response = ResponseTelegram.from_esp3_packet(packet.to_esp3())

    assert response.return_code == ResponseCode.OK
    assert response.response_data == bytes.fromhex("ff801280")
    assert response.optional_data == b""


def test_version_answer_translates_to_response_with_versions():
    packet = make_answer(ESP2MessageCode.INF_SW_VER, bytes.fromhex("0201000002040204"))
    response = ResponseTelegram.from_esp3_packet(packet.to_esp3())

    assert response.return_code == ResponseCode.OK
    assert response.response_data == bytes.fromhex("0201000002040204")


def test_id_range_error_translates_to_error_response():
    # the answer of an ESP2 module to a transmit request with a sender outside its ID range
    packet = ESP2Packet.from_bytes(bytes.fromhex("a55a8b22000000000000000000" + "ad"))
    response = ResponseTelegram.from_esp3_packet(packet.to_esp3())

    assert packet.org == ESP2MessageCode.ERR_TX_IDRANGE
    assert response.return_code == ResponseCode.ERROR


def test_unknown_answer_translates_to_error_response():
    response = ResponseTelegram.from_esp3_packet(make_answer(0x19).to_esp3())

    assert response.return_code == ResponseCode.ERROR


# ---------------------------------------------------------------------------
# ESP3 -> ESP2
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rorg", "payload", "org", "data"),
    [
        (RORG.RORG_RPS, "70", ESP2ORG.ORG_RPS, "70000000"),
        (RORG.RORG_1BS, "09", ESP2ORG.ORG_1BS, "09000000"),
        (RORG.RORG_4BS, "02640009", ESP2ORG.ORG_4BS, "02640009"),
    ],
)
def test_from_esp3_builds_transmit_packet(rorg, payload, org, data):
    esp3 = ERP1Telegram(
        rorg=rorg,
        telegram_data=bytes.fromhex(payload),
        sender=EURID("01:23:45:67"),
        status=0x30,
    ).to_esp3()

    packet = ESP2Packet.from_esp3(esp3)

    assert packet.header_sequence == ESP2HeaderSequence.TRT
    assert packet.org == org
    assert packet.data == bytes.fromhex(data)
    assert packet.sender == SENDER
    assert packet.status == 0x30
    assert packet.to_bytes()[2] == 0x6B


def test_from_esp3_rejects_telegram_types_esp2_cannot_carry():
    vld = ERP1Telegram(
        rorg=RORG.RORG_VLD,
        telegram_data=bytes.fromhex("0100"),
        sender=EURID("01:23:45:67"),
    ).to_esp3()

    with pytest.raises(ValueError):
        ESP2Packet.from_esp3(vld)


def test_from_esp3_translates_read_base_id_command():
    packet = ESP2Packet.from_esp3(CommonCommandTelegram.CO_RD_IDBASE().to_esp3_packet())

    assert packet.to_bytes() == bytes.fromhex("a55aab58000000000000000000" + "03")


def test_from_esp3_translates_read_version_command():
    packet = ESP2Packet.from_esp3(
        CommonCommandTelegram.CO_RD_VERSION().to_esp3_packet()
    )

    assert packet.to_bytes() == bytes.fromhex("a55aab4b000000000000000000" + "f6")


def test_from_esp3_rejects_commands_without_esp2_equivalent():
    write_base_id = CommonCommandTelegram.CO_WR_IDBASE(BaseAddress("FF:80:12:80"))

    with pytest.raises(ValueError):
        ESP2Packet.from_esp3(write_base_id.to_esp3_packet())


def test_from_esp3_rejects_other_packet_types():
    with pytest.raises(ValueError):
        ESP2Packet.from_esp3(ESP3Packet(ESP3PacketType.EVENT, b"\x01", b""))


# ---------------------------------------------------------------------------
# EnOceanSerialProtocol2
# ---------------------------------------------------------------------------


def test_protocol_emits_one_packet(protocol, gateway):
    protocol.data_received(RPS_PRESS)

    assert len(gateway.packets) == 1
    assert gateway.packets[0].packet_type == ESP3PacketType.RADIO_ERP1
    assert gateway.packets[0].data == bytes.fromhex("f670" + "01234567" + "30")
    assert gateway.packets[0].optional == b""


def test_protocol_handles_back_to_back_packets(protocol, gateway):
    protocol.data_received(RPS_PRESS + RPS_RELEASE)

    assert [packet.data[1] for packet in gateway.packets] == [0x70, 0x00]


@pytest.mark.parametrize("split", range(1, len(RPS_PRESS)))
def test_protocol_reassembles_split_packet(protocol, gateway, split):
    protocol.data_received(RPS_PRESS[:split])
    assert gateway.packets == []

    protocol.data_received(RPS_PRESS[split:])
    assert len(gateway.packets) == 1


def test_protocol_skips_garbage_before_sync(protocol, gateway):
    protocol.data_received(b"\x00\x17\xa5\x00" + RPS_PRESS)

    assert len(gateway.packets) == 1


def test_protocol_resyncs_after_corrupted_packet(protocol, gateway):
    corrupted = RPS_PRESS[:-1] + bytes([RPS_PRESS[-1] ^ 0x01])
    protocol.data_received(corrupted + RPS_RELEASE)

    assert [packet.data[1] for packet in gateway.packets] == [0x00]


def test_protocol_emits_telegrams_from_learned_transmitters(protocol, gateway):
    packet = ESP2Packet(
        ESP2HeaderSequence.RRT_KNOWN_ID, ESP2ORG.ORG_RPS, b"\x70\x00\x00\x00", SENDER
    )
    protocol.data_received(packet.to_bytes())

    assert len(gateway.packets) == 1
    assert gateway.packets[0].packet_type == ESP3PacketType.RADIO_ERP1


def test_protocol_ignores_packets_from_host_to_module(protocol, gateway):
    transmit = ESP2Packet(ESP2HeaderSequence.TRT, ESP2ORG.ORG_RPS, bytes(4), SENDER)
    command = ESP2Packet.command(ESP2CommandCode.RD_IDBASE)
    protocol.data_received(transmit.to_bytes() + command.to_bytes() + RPS_PRESS)

    assert len(gateway.packets) == 1


def test_protocol_emits_answers_of_the_module_as_responses(protocol, gateway):
    protocol.data_received(make_answer(ESP2MessageCode.OK).to_bytes())

    assert len(gateway.packets) == 1
    assert gateway.packets[0].packet_type == ESP3PacketType.RESPONSE
    assert gateway.packets[0].data == bytes([ResponseCode.OK])


def test_protocol_serializes_radio_telegram_as_transmit_request(protocol):
    esp3 = ERP1Telegram(
        rorg=RORG.RORG_RPS,
        telegram_data=b"\x70",
        sender=BaseAddress("FF:80:12:80"),
        status=0x30,
    ).to_esp3()

    assert protocol.serialize(esp3) == bytes.fromhex(
        "a55a6b0570000000ff80128030" + "21"
    )


def test_protocol_refuses_to_serialize_what_esp2_cannot_carry(protocol):
    vld = ERP1Telegram(
        rorg=RORG.RORG_VLD,
        telegram_data=bytes.fromhex("0100"),
        sender=BaseAddress("FF:80:12:80"),
    ).to_esp3()

    with pytest.raises(ValueError):
        protocol.serialize(vld)


def test_protocol_ignores_unsupported_org(protocol, gateway):
    protocol.data_received(make_packet(0x0A, bytes(4)).to_bytes() + RPS_PRESS)

    assert len(gateway.packets) == 1


def test_protocol_survives_gateway_errors(protocol, gateway, caplog):
    def fail(packet: ESP3Packet) -> None:
        raise RuntimeError("boom")

    caplog.set_level(logging.DEBUG, logger="enocean_async.protocol.esp2.protocol")
    gateway.process_esp3_packet = fail
    protocol.data_received(RPS_PRESS)

    assert caplog.records[0].exc_info is not None


def test_protocol_forwards_connection_events(protocol, gateway):
    protocol.connection_made(None)
    assert gateway.connected

    error = OSError("unplugged")
    protocol.connection_lost(error)
    assert gateway.lost == [error]


# ---------------------------------------------------------------------------
# Telegrams of types ESP2 has no ORG for, passed by the module
# ---------------------------------------------------------------------------

# As an Eltako FAM-USB (stock firmware) handed over what an Eltako FMS55ESB sent, with the
# sender replaced: the RORG in place of the ORG, all data bytes, and a LENGTH that counts them.
VLD_DATA = bytes.fromhex("9f95002bcc2b127060")
VLD_FRAME = bytes.fromhex("a55a10d2" + "9f95002bcc2b127060" + "0123456780" + "6a")
UTE_DATA = bytes.fromhex("40ff0b004114d2")
UTE_FRAME = bytes.fromhex("a55a0ed4" + "40ff0b004114d2" + "0123456780" + "a3")
# a SIGNAL telegram: energy status, 34 %
SIGNAL_DATA = bytes.fromhex("0622")
SIGNAL_FRAME = bytes.fromhex("a55a09d0" + "0622" + "0123456780" + "51")
# the same frame with a RORG no module was seen to pass (MSC): it is not translated
MSC_FRAME = bytes.fromhex("a55a09d1" + "0622" + "0123456780" + "52")


def with_length_field(length: int, size: int) -> bytes:
    """A packet of `size` bytes with a correct checksum whose LENGTH field says `length`."""
    body = bytes([length, 0xD2]) + bytes(size - 5)
    return RPS_PRESS[:2] + body + bytes([checksum(body)])


@pytest.mark.parametrize(
    ("frame", "org", "data"),
    [
        pytest.param(VLD_FRAME, RORG.RORG_VLD, VLD_DATA, id="vld"),
        pytest.param(UTE_FRAME, RORG.RORG_UTE, UTE_DATA, id="ute"),
        pytest.param(SIGNAL_FRAME, RORG.RORG_SIGNAL, SIGNAL_DATA, id="signal"),
    ],
)
def test_from_bytes_parses_a_packet_of_another_length(frame, org, data):
    packet = ESP2Packet.from_bytes(frame)

    assert packet.header_sequence == ESP2HeaderSequence.RRT
    assert packet.org == org
    assert packet.data == data
    assert packet.sender == SENDER
    assert packet.status == 0x80
    assert packet.to_bytes() == frame


@pytest.mark.parametrize(
    "frame",
    [
        pytest.param(VLD_FRAME[:-1], id="cut_short"),
        pytest.param(VLD_FRAME + b"\x00", id="one_byte_more"),
        pytest.param(VLD_FRAME[:-1] + b"\x00", id="bad_checksum"),
        pytest.param(with_length_field(7, 10), id="length_field_too_small"),
        pytest.param(with_length_field(22, 25), id="length_field_too_large"),
        pytest.param(with_length_field(16, 20), id="length_field_and_size_disagree"),
        pytest.param(b"\xa5\x5a", id="shorter_than_a_header"),
    ],
)
def test_from_bytes_rejects_a_malformed_packet_of_another_length(frame):
    with pytest.raises(ValueError):
        ESP2Packet.from_bytes(frame)


@pytest.mark.parametrize(
    ("frame", "length"),
    [(RPS_PRESS, 14), (VLD_FRAME, 19), (UTE_FRAME, 17), (SIGNAL_FRAME, 12)],
)
def test_packet_length_follows_the_length_field(frame, length):
    assert packet_length(frame[:3]) == length == len(frame)


@pytest.mark.parametrize("length", [0, 7, 22, 31])
def test_packet_length_rejects_a_length_field_no_packet_has(length):
    with pytest.raises(ValueError):
        packet_length(bytes([0xA5, 0x5A, length]))


@pytest.mark.parametrize("count", [1, 14])
def test_passed_telegram_has_one_to_fourteen_data_bytes(count):
    packet = ESP2Packet(
        ESP2HeaderSequence.RRT, RORG.RORG_VLD, bytes(count), SENDER, 0x80
    )
    raw = packet.to_bytes()

    assert packet_length(raw) == len(raw) == count + 10
    assert ESP2Packet.from_bytes(raw) == packet


def test_constructor_takes_other_data_lengths_only_for_a_passed_telegram():
    received = ESP2Packet(ESP2HeaderSequence.RRT, RORG.RORG_VLD, VLD_DATA, SENDER)
    assert len(received.to_bytes()) == 19

    with pytest.raises(ValueError):  # a type ESP2 numbers has four data bytes
        ESP2Packet(ESP2HeaderSequence.RRT, ESP2ORG.ORG_4BS, VLD_DATA, SENDER)
    with pytest.raises(ValueError):  # a transmit request has four data bytes
        ESP2Packet(ESP2HeaderSequence.TRT, RORG.RORG_VLD, VLD_DATA, SENDER)
    with pytest.raises(ValueError):  # no radio telegram has 15 data bytes
        ESP2Packet(ESP2HeaderSequence.RRT, RORG.RORG_VLD, bytes(15), SENDER)
    with pytest.raises(ValueError):  # or none
        ESP2Packet(ESP2HeaderSequence.RRT, RORG.RORG_VLD, b"", SENDER)


def test_passed_vld_telegram_translates_to_erp1():
    erp1 = ERP1Telegram.from_esp3(ESP2Packet.from_bytes(VLD_FRAME).to_esp3())

    assert erp1.rorg == RORG.RORG_VLD
    assert erp1.telegram_data == VLD_DATA
    assert erp1.sender == EURID("01:23:45:67")
    assert erp1.status == 0x80


def test_passed_ute_telegram_translates_to_a_teach_in():
    erp1 = ERP1Telegram.from_esp3(ESP2Packet.from_bytes(UTE_FRAME).to_esp3())

    assert UTEMessage.from_erp1(erp1).eep == EEP("D2-14-41")


def test_passed_signal_telegram_translates_to_erp1():
    erp1 = ERP1Telegram.from_esp3(ESP2Packet.from_bytes(SIGNAL_FRAME).to_esp3())

    assert erp1.rorg == RORG.RORG_SIGNAL
    assert erp1.telegram_data == SIGNAL_DATA
    assert erp1.sender == EURID("01:23:45:67")


@pytest.mark.parametrize(
    "packet",
    [
        pytest.param(ESP2Packet.from_bytes(MSC_FRAME), id="msc"),
        pytest.param(
            ESP2Packet(ESP2HeaderSequence.RRT, 0xC5, bytes(2), SENDER),
            id="a_type_the_library_has_no_rorg_for",
        ),
    ],
)
def test_passed_telegram_of_a_type_not_seen_from_a_module_is_not_translated(packet):
    with pytest.raises(ValueError):
        packet.to_esp3()


def test_transmit_request_with_a_rorg_is_not_translated():
    with pytest.raises(ValueError):
        ESP2Packet(ESP2HeaderSequence.TRT, RORG.RORG_VLD, bytes(4), SENDER).to_esp3()


def test_protocol_emits_a_passed_vld_telegram(protocol, gateway):
    protocol.data_received(VLD_FRAME)

    assert len(gateway.packets) == 1
    assert gateway.packets[0].packet_type == ESP3PacketType.RADIO_ERP1
    assert gateway.packets[0].data == b"\xd2" + VLD_DATA + SENDER + b"\x80"


def test_protocol_handles_back_to_back_packets_of_different_lengths(protocol, gateway):
    protocol.data_received(
        RPS_PRESS + VLD_FRAME + UTE_FRAME + SIGNAL_FRAME + RPS_RELEASE
    )

    received = [packet.data[0] for packet in gateway.packets]
    assert received == [0xF6, 0xD2, 0xD4, 0xD0, 0xF6]


@pytest.mark.parametrize("split", range(1, len(VLD_FRAME)))
def test_protocol_reassembles_a_split_packet_of_another_length(
    protocol, gateway, split
):
    protocol.data_received(VLD_FRAME[:split])
    assert gateway.packets == []

    protocol.data_received(VLD_FRAME[split:])
    assert len(gateway.packets) == 1


# sync bytes and a fitting length byte in the data: no packet, as long as its checksum fails
SYNC_IN_DATA = make_packet(
    RORG.RORG_VLD, bytes.fromhex("a55a08") + bytes(11), 0x80
).to_bytes()


@pytest.mark.parametrize("split", range(1, len(SYNC_IN_DATA)))
def test_protocol_reassembles_a_split_packet_with_sync_bytes_in_its_data(
    protocol, gateway, split
):
    protocol.data_received(SYNC_IN_DATA[:split])
    assert gateway.packets == []

    protocol.data_received(SYNC_IN_DATA[split:])
    assert [len(packet.data) for packet in gateway.packets] == [1 + 14 + 5]


def test_protocol_drops_a_telegram_it_cannot_translate_and_goes_on(protocol, gateway):
    protocol.data_received(MSC_FRAME + RPS_PRESS)

    assert [packet.data[0] for packet in gateway.packets] == [0xF6]


def test_protocol_takes_a_telegram_it_cannot_translate_as_one_packet(
    protocol, gateway, caplog
):
    caplog.set_level(logging.DEBUG, logger="enocean_async.protocol.esp2.protocol")

    protocol.data_received(MSC_FRAME)

    # said once and without a traceback: such telegrams may be everyday traffic
    assert len(caplog.records) == 1
    assert "Ignoring ESP2 packet" in caplog.records[0].getMessage()
    assert caplog.records[0].exc_info is None


def test_protocol_resyncs_after_a_length_field_that_reaches_into_the_next_packet(
    protocol, gateway
):
    claims_24_bytes = VLD_FRAME[:2] + b"\x15" + VLD_FRAME[3:]
    protocol.data_received(claims_24_bytes + RPS_PRESS + RPS_RELEASE)

    assert [packet.data[1] for packet in gateway.packets] == [0x70, 0x00]


@pytest.mark.parametrize(
    ("complete", "packet_type"),
    [
        pytest.param(RPS_PRESS, ESP3PacketType.RADIO_ERP1, id="telegram"),
        pytest.param(
            make_answer(ESP2MessageCode.OK).to_bytes(),
            ESP3PacketType.RESPONSE,
            id="answer_of_the_module",
        ),
    ],
)
def test_protocol_drops_a_broken_start_once_the_bytes_it_claims_have_arrived(
    protocol, gateway, complete, packet_type
):
    # the start claims 19 bytes: it is taken as a packet until they have arrived
    protocol.data_received(VLD_FRAME[:4] + complete)
    assert gateway.packets == []

    protocol.data_received(RPS_RELEASE)

    assert [packet.packet_type for packet in gateway.packets] == [
        packet_type,
        ESP3PacketType.RADIO_ERP1,
    ]


@pytest.mark.parametrize("split", range(4, 24))
def test_data_bytes_of_a_telegram_are_never_taken_as_a_packet(protocol, gateway, split):
    """The data of a VLD telegram comes from the radio: here it is an answer "OK" of the module."""
    answer = make_answer(ESP2MessageCode.OK).to_bytes()
    frame = ESP2Packet(
        ESP2HeaderSequence.RRT, RORG.RORG_VLD, answer, SENDER, 0x80
    ).to_bytes()

    protocol.data_received(frame[:split])
    protocol.data_received(frame[split:])

    assert [packet.packet_type for packet in gateway.packets] == [
        ESP3PacketType.RADIO_ERP1
    ]
    assert gateway.packets[0].data[1:15] == answer


def test_protocol_resyncs_after_a_corrupted_packet_of_another_length(protocol, gateway):
    corrupted = VLD_FRAME[:-1] + bytes([VLD_FRAME[-1] ^ 0x01])
    protocol.data_received(corrupted + RPS_RELEASE)

    assert [packet.data[1] for packet in gateway.packets] == [0x00]


@pytest.mark.parametrize("length", [7, 22, 31])
def test_protocol_does_not_wait_for_a_packet_no_length_field_allows(
    protocol, gateway, length
):
    protocol.data_received(bytes([0xA5, 0x5A, length]) + RPS_PRESS)

    assert len(gateway.packets) == 1
