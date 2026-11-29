"""Parsing of ERP1 telegrams from ESP3 packets."""

from enocean_async import EURID, BaseAddress, BroadcastAddress
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.esp3.packet import ESP3Packet, ESP3PacketType

# D2 telegram with 4 data bytes from sender 01:02:03:04, status 0x00
VLD_DATA = bytes.fromhex("D2" + "04016000" + "01020304" + "00")


def parse(destination: str, data: bytes = VLD_DATA) -> ERP1Telegram:
    optional = bytes.fromhex("01" + destination + "2D" + "00")
    return ERP1Telegram.from_esp3(ESP3Packet(ESP3PacketType.RADIO_ERP1, data, optional))


def test_telegram_addressed_to_a_eurid():
    telegram = parse("0512ABCD")

    assert telegram.rorg == RORG.RORG_VLD
    assert telegram.sender == EURID("01:02:03:04")
    assert telegram.destination == EURID("05:12:AB:CD")
    assert isinstance(telegram.destination, EURID)


def test_broadcast_telegram():
    telegram = parse("FFFFFFFF")

    assert isinstance(telegram.destination, BroadcastAddress)


def test_telegram_addressed_to_a_base_address():
    """ESP3 allows any ID as destination, and a device address can be a base address."""
    telegram = parse("FF800001")

    assert telegram.destination == BaseAddress("FF:80:00:01")
    assert isinstance(telegram.destination, BaseAddress)


def test_telegram_without_optional_data_has_no_destination():
    telegram = ERP1Telegram.from_esp3(
        ESP3Packet(ESP3PacketType.RADIO_ERP1, VLD_DATA, b"")
    )

    assert telegram.destination is None
    assert telegram.sub_tel_num is None
