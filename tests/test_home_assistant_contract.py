"""The API that Home Assistant core's EnOcean integration uses.

Home Assistant core (homeassistant/components/enocean) depends on enocean-async. Its
own tests mock the gateway and the dongle detection, so a change in behaviour here
would only show up for its users. Each test names the place in core that relies on
it (file in homeassistant/components/enocean, or core's tests).

A failing test here is a breaking change for Home Assistant: keep the behaviour, or
change core first and list the change under "Breaking changes" in the changelog.

Checked against core's dev branch on 2026-12-13, which pins enocean-async 0.20.2.
"""

import importlib

from fake_esp3 import FakeESP3Module, install, settle
import pytest

from enocean_async import (
    EEP,
    EEP_SPECIFICATIONS,
    EURID,
    BaseAddress,
    Gateway,
    SerialProtocol,
    detect_serial_protocol,
)
from enocean_async.address import Address
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.esp3.packet import ESP3Packet, ESP3PacketType

DEVICE = EURID("DE:AD:BE:EF")


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway(port="/dev/null", protocol=SerialProtocol("esp3"))
    await gateway.start()
    yield gateway
    await gateway.stop()


@pytest.mark.parametrize(
    ("module_name", "name"),
    [
        ("enocean_async", "Gateway"),  # __init__.py
        ("enocean_async", "SerialProtocol"),  # __init__.py, config_flow.py
        ("enocean_async", "detect_serial_protocol"),  # config_flow.py
        ("enocean_async", "EURID"),  # entity.py, tests
        ("enocean_async", "BaseAddress"),  # entity.py, tests
        ("enocean_async", "SenderAddress"),  # entity.py
        ("enocean_async", "EEP"),  # sensor.py, switch.py
        ("enocean_async", "EEP_SPECIFICATIONS"),  # sensor.py, switch.py
        ("enocean_async.address", "Address"),  # entity.py
        ("enocean_async.eep.handler", "EEPHandler"),  # sensor.py, switch.py
        ("enocean_async.eep.message", "EEPMessage"),  # sensor.py, switch.py
        ("enocean_async.protocol.erp1.telegram", "ERP1Telegram"),  # all platforms
        ("enocean_async.protocol.erp1.rorg", "RORG"),  # tests
        ("enocean_async.protocol.esp3.packet", "ESP3Packet"),  # entity.py
        (
            "enocean_async.protocol.esp3.packet",
            "ESP3PacketType",
        ),  # entity.py, light.py, switch.py
    ],
)
def test_import_paths(module_name: str, name: str) -> None:
    """Core imports these names from these modules."""
    assert hasattr(importlib.import_module(module_name), name)


@pytest.mark.parametrize(
    ("value", "protocol"),
    [("esp2", SerialProtocol.ESP2), ("esp3", SerialProtocol.ESP3)],
)
def test_serial_protocol_values(value: str, protocol: SerialProtocol) -> None:
    """Config entries store the protocol as its value (__init__.py, config_flow.py)."""
    assert SerialProtocol(value) is protocol


# --- detection (config_flow.py)


async def test_detection_finds_an_esp3_module(module: FakeESP3Module) -> None:
    """The config flow lists a port only if a dongle answers on it."""
    assert await detect_serial_protocol("/dev/null") is SerialProtocol.ESP3


async def test_detection_returns_none_for_a_missing_port() -> None:
    """The config flow checks many ports at once with asyncio.gather: none may raise."""
    assert await detect_serial_protocol("/nonexistent/port") is None


# --- starting and stopping (__init__.py)


async def test_start_raises_connection_error_if_the_port_cannot_be_opened() -> None:
    """Core turns a ConnectionError into ConfigEntryNotReady and then calls stop()."""
    gateway = Gateway(port="/nonexistent/port", protocol=SerialProtocol.ESP3)
    with pytest.raises(ConnectionError):
        await gateway.start()
    await gateway.stop()


async def test_start_raises_connection_error_if_the_module_does_not_answer(
    module: FakeESP3Module,
) -> None:
    """A port that opens but has no module behind it must not set up the entry."""
    module.write = lambda data: None
    gateway = Gateway(port="/dev/null", protocol=SerialProtocol.ESP3)
    with pytest.raises(ConnectionError):
        await gateway.start()
    await gateway.stop()


# --- receiving (__init__.py, entity.py and the platforms)


async def test_raw_callback_gets_telegrams_from_unregistered_senders(
    gateway: Gateway, module: FakeESP3Module
) -> None:
    """Core registers no devices: its YAML entities filter the raw telegrams by sender."""
    received: list[ERP1Telegram] = []
    gateway.add_erp1_received_callback(received.append)

    module.receive(ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("02320009"), DEVICE))
    await settle()

    assert len(received) == 1
    telegram = received[0]
    assert telegram.sender == DEVICE
    assert telegram.rorg == 0xA5
    assert telegram.telegram_data[0] == 0x02
    assert telegram.telegram_data[1] == 0x32


def test_rps_status_byte() -> None:
    """binary_sensor.py tells T21/NU of a rocker apart by the status byte (0x30, 0x20)."""
    telegram = ERP1Telegram(RORG.RORG_RPS, bytes([0x30]), DEVICE, 0x30)
    assert telegram.status == 0x30
    assert telegram.telegram_data[0] == 0x30


# --- addresses (entity.py)


@pytest.mark.parametrize(
    ("configured_id", "address_type"),
    [([0x05, 0x96, 0xBA, 0x33], EURID), ([0xFF, 0x80, 0x00, 0x01], BaseAddress)],
)
def test_configured_id_is_matched_against_the_sender(
    configured_id: list[int], address_type: type[EURID] | type[BaseAddress]
) -> None:
    """A YAML id becomes an EURID or a base address that equals a telegram's sender."""
    address = Address(configured_id)
    assert address.is_eurid == (address_type is EURID)
    assert address.is_base_address == (address_type is BaseAddress)

    sender = address_type(int(address))
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes(4), sender)
    assert telegram.sender == address_type(int(address))


def test_invalid_configured_id_raises_value_error() -> None:
    """entity.py catches ValueError for an id that is not an address."""
    with pytest.raises(ValueError):
        Address([0x01, 0x02, 0x03])


# --- sending (entity.py, light.py, switch.py)


async def test_send_esp3_packet_sends_the_radio_telegram(
    gateway: Gateway, module: FakeESP3Module
) -> None:
    """Entities build ESP3 packets themselves and send them through the gateway."""
    # light.py: turn_off with sender FF:80:00:01, no optional data
    data = bytes.fromhex("a502000108ff80000100")
    await gateway.send_esp3_packet(
        ESP3Packet(ESP3PacketType(0x01), data=data, optional=b"")
    )

    telegram = module.sent_telegrams[-1]
    assert telegram.rorg == 0xA5
    assert telegram.telegram_data == bytes.fromhex("02000108")
    assert telegram.sender == BaseAddress("FF:80:00:01")


def test_esp3_packet_keeps_data_and_optional() -> None:
    """Core's tests read packet.data and packet.optional of what an entity sends."""
    packet = ESP3Packet(
        ESP3PacketType(0x01),
        data=bytes.fromhex("d20101640000000000"),
        optional=bytes.fromhex("03deadbeefff00"),
    )
    assert packet.data == bytes.fromhex("d20101640000000000")
    assert packet.optional == bytes.fromhex("03deadbeefff00")


# --- decoding with EEPHandler (sensor.py, switch.py)


def test_a5_12_01_fields() -> None:
    """The power sensor reads DT, MR and DIV of A5-12-01 (data from core's tests)."""
    spec = EEP_SPECIFICATIONS.get(EEP("A5-12-01"))
    assert spec is not None

    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("0000640c"), DEVICE)
    raw = EEPHandler(spec).decode(telegram).raw

    assert (raw["DT"], raw["MR"], raw["DIV"]) == (1, 100, 0)


def test_d2_01_01_fields() -> None:
    """The switch reads CMD, I/O and OV of D2-01 (data from core's tests)."""
    spec = EEP_SPECIFICATIONS.get(EEP("D2-01-01"))
    assert spec is not None

    telegram = ERP1Telegram(RORG.RORG_VLD, bytes.fromhex("046164"), DEVICE)
    raw = EEPHandler(spec).decode(telegram).raw

    assert (raw["CMD"], raw["I/O"], raw["OV"]) == (4, 1, 100)
