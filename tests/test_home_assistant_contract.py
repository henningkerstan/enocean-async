"""The API that Home Assistant core's EnOcean integration uses.

Home Assistant core (homeassistant/components/enocean) depends on enocean-async. Its
own tests mock the gateway and the dongle detection, so a change in behaviour here
would only show up for its users. Each test names the place in core that relies on
it (file in homeassistant/components/enocean, or core's tests).

A failing test here is a breaking change for Home Assistant: keep the behaviour, or
change core first and list the change under "Breaking changes" in the changelog.

The first part is what core's dev branch uses (checked on 2026-12-27, which pins
enocean-async 0.22.0). The second part is the device API that the planned extensions of
the integration use (devices added from the library's catalog, their entities and
observations, and commands), checked on 2026-12-20 against a branch that combines them,
which pins 0.20.7, and on 2026-12-27 against the draft of the event platform for rocker
switches (event.py).
"""

import dataclasses
import importlib

from fake_esp3 import BASE_ID, MODULE_EURID, FakeESP3Module, settle
import pytest

from enocean_async import (
    DEVICE_TYPES,
    EEP,
    EEP_SPECIFICATIONS,
    EURID,
    Action,
    BaseAddress,
    CentralDim,
    CentralDimOff,
    CentralSwitch,
    Entity,
    Gateway,
    LearnTelegram,
    Observable,
    Observation,
    SerialProtocol,
    SetSwitchOutput,
    ValueKind,
    detect_serial_protocol,
)
from enocean_async.address import Address
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.esp3.packet import ESP3Packet, ESP3PacketType
from enocean_async.protocol.esp3.response import ResponseCode

DEVICE = EURID("DE:AD:BE:EF")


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
        ("enocean_async.gateway", "VersionInfo"),  # tests
        ("enocean_async.protocol.version", "VersionIdentifier"),  # tests
    ],
)
def test_import_paths(module_name: str, name: str) -> None:
    """Core imports these names from these modules."""
    assert hasattr(importlib.import_module(module_name), name)


async def test_version_info_identifies_the_gateway_device(
    module: FakeESP3Module,
) -> None:
    """__init__.py creates the gateway's device from version_info: the EURID as serial number,
    the application version as sw_version."""
    gateway = Gateway(port="/dev/null", protocol=SerialProtocol.ESP3)
    await gateway.start()
    try:
        version_info = gateway.version_info
        assert version_info is not None
        assert version_info.eurid == MODULE_EURID
        assert version_info.app_version.version_string == "2.11.1"
    finally:
        await gateway.stop()


def test_version_info_is_built_by_keyword() -> None:
    """Core's tests build a VersionInfo by keyword and change it with dataclasses.replace."""
    from enocean_async.gateway import VersionInfo
    from enocean_async.protocol.version import VersionIdentifier

    version_info = VersionInfo(
        app_version=VersionIdentifier(2, 11, 1, 0),
        api_version=VersionIdentifier(2, 6, 3, 0),
        eurid=EURID("05:00:00:01"),
        device_version=0,
        app_description="GATEWAYCTRL",
    )
    replaced = dataclasses.replace(version_info, eurid=EURID("05:00:00:02"))

    assert replaced.eurid == EURID("05:00:00:02")
    assert replaced.app_version.version_string == "2.11.1"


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
    [([0x01, 0x23, 0x45, 0x67], EURID), ([0xFF, 0x80, 0x00, 0x01], BaseAddress)],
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


# === The device API of the planned extensions of the integration ===========================
# The comments name the file in homeassistant/components/enocean of the branch that combines
# them.


@pytest.mark.parametrize(
    ("module_name", "name"),
    [
        ("enocean_async", "DEVICE_TYPES"),  # __init__.py, config_flow.py
        ("enocean_async", "DeviceAddress"),  # all platforms
        ("enocean_async", "DeviceType"),  # all platforms
        ("enocean_async", "Entity"),  # __init__.py, sensor.py
        ("enocean_async", "Observable"),  # const.py, all platforms
        ("enocean_async", "Observation"),  # __init__.py, all platforms
        ("enocean_async", "Action"),
        ("enocean_async", "Instruction"),  # entity.py
        ("enocean_async", "LearnTelegram"),  # button.py, config_flow.py
        ("enocean_async", "CentralDim"),  # light.py
        ("enocean_async", "CentralDimOff"),  # light.py
        ("enocean_async", "CentralSwitch"),  # switch.py
        ("enocean_async", "SetSwitchOutput"),  # switch.py
        ("enocean_async.protocol.esp3.response", "ResponseCode"),  # entity.py
        ("enocean_async.semantics.entity", "EntityType"),  # event.py
    ],
)
def test_import_paths_of_the_device_api(module_name: str, name: str) -> None:
    """The integration imports these names from these modules."""
    assert hasattr(importlib.import_module(module_name), name)


# --- the catalog (config_flow.py, __init__.py)


@pytest.mark.parametrize(
    "device_type_id",
    # the IDs core's tests store in config subentries
    [
        "EEP/A5-02-05",
        "EEP/A5-10-06",
        "EEP/A5-30-03",
        "EEP/D2-14-41",
        "EEP/F6-02-01",
        "ELTAKO/F4USM61B/A5-07-01",
        "ELTAKO/FSR61",
    ],
)
def test_stored_device_type_ids_are_in_the_catalog(device_type_id: str) -> None:
    """A device subentry stores the ID of its device type and looks it up in DEVICE_TYPES."""
    assert DEVICE_TYPES[device_type_id].id == device_type_id


def test_device_types_are_keyed_by_their_id() -> None:
    """__init__.py looks a stored ID up; config_flow.py offers the IDs as options."""
    assert all(key == device_type.id for key, device_type in DEVICE_TYPES.items())


def test_device_type_attributes() -> None:
    """The config flow labels a device type, and tells products from profiles by manufacturer."""
    generic = DEVICE_TYPES["EEP/A5-02-05"]
    product = DEVICE_TYPES["ELTAKO/FSR61"]

    assert generic.manufacturer is None
    assert generic.eep == EEP("A5-02-05")
    assert product.manufacturer is not None
    assert isinstance(product.model, str)
    assert isinstance(product.description, str)
    assert isinstance(EEP_SPECIFICATIONS[product.eep].entities[0], Entity)


@pytest.mark.parametrize(
    ("device_type_id", "addressed"),
    [("EEP/D2-01-12", True), ("ELTAKO/FSR61", False)],
)
def test_uses_addressed_sending(device_type_id: str, addressed: bool) -> None:
    """config_flow.py gives an actuator a sender slot of its own unless it is addressed."""
    eep = DEVICE_TYPES[device_type_id].eep
    assert EEP_SPECIFICATIONS[eep].uses_addressed_sending is addressed


# --- observables (const.py, binary_sensor.py, event.py)


@pytest.mark.parametrize(
    ("observable", "unit"),
    [
        (Observable.TEMPERATURE, "°C"),
        (Observable.HUMIDITY, "%"),
        (Observable.POWER, "W"),
        (Observable.ENERGY, "Wh"),
        (Observable.ILLUMINATION, "lx"),
        (Observable.VOLTAGE, "V"),
        (Observable.CO2, "ppm"),
        (Observable.TVOC, "ppb"),
        (Observable.TVOC_MASS, "μg/m³"),
        (Observable.VOC_INDEX, None),
        (Observable.WIND_SPEED, "m/s"),
        (Observable.ENERGY_LEVEL, "%"),
        (Observable.BACKUP_BATTERY_LEVEL, "%"),
        (Observable.ACCELERATION, "g"),
    ],
    ids=lambda o: o.value if isinstance(o, Observable) else None,
)
def test_sensor_observables(observable: Observable, unit: str | None) -> None:
    """const.py maps these to sensors with the unit the values are in."""
    assert observable.kind is ValueKind.SCALAR
    assert observable.unit == unit


@pytest.mark.parametrize(
    "observable",
    [
        Observable.WATER_DETECTED,
        Observable.MOTION,
        Observable.CONTACT_STATE,
        Observable.VIBRATION,
        Observable.RAIN,
        Observable.BATTERY_LOW,
    ],
    ids=lambda o: o.value,
)
def test_binary_sensor_observables(observable: Observable) -> None:
    """const.py maps these to binary sensors, whose state is the value."""
    assert observable.kind is ValueKind.BINARY


@pytest.mark.parametrize(
    ("observable", "values"),
    [
        (Observable.WINDOW_STATE, ["open", "tilted", "closed"]),
        (
            Observable.HARVESTER_ENERGY,
            ["very_good", "good", "average", "bad", "very_bad"],
        ),
    ],
    ids=lambda o: o.value if isinstance(o, Observable) else None,
)
def test_enum_sensor_options(observable: Observable, values: list[str]) -> None:
    """const.py takes the options of an enum sensor from possible_values; strings.json translates them."""
    assert observable.possible_values == values


def test_buttons_are_entities_of_type_event() -> None:
    """event.py sets up an event entity for each entity of type EVENT of a device."""
    from enocean_async.semantics.entity import EntityType

    spec = EEP_SPECIFICATIONS[EEP("F6-02-01")]
    events = [e.id for e in spec.entities if e.entity_type == EntityType.EVENT]

    assert events == ["a0", "a1", "b0", "b1"]
    assert EntityType.EVENT == "event"


def test_rocker_buttons_report_the_mapped_events() -> None:
    """event.py maps pressed, clicked, held and released to event types."""
    spec = EEP_SPECIFICATIONS[EEP("F6-02-01")]
    buttons = [e for e in spec.entities if Observable.BUTTON_EVENT in e.observables]

    assert [e.id for e in buttons] == ["a0", "a1", "b0", "b1"]
    for button in buttons:
        assert button.possible_values(Observable.BUTTON_EVENT) == [
            "pressed",
            "clicked",
            "held",
            "released",
        ]


# --- devices (__init__.py, config_flow.py and the platforms)


async def test_added_device_has_a_spec_until_it_is_removed(gateway: Gateway) -> None:
    """Devices are added at setup and removed when their subentry is gone."""
    device_type = DEVICE_TYPES["EEP/A5-02-05"]
    assert gateway.device_spec(DEVICE) is None

    gateway.add_device(DEVICE, device_type)
    spec = gateway.device_spec(DEVICE)

    assert spec is not None
    assert spec.device_type is device_type
    assert "temperature" in [e.id for e in spec.entities]
    assert set(gateway.device_specs) == {DEVICE}

    gateway.remove_device(DEVICE)

    assert gateway.device_spec(DEVICE) is None
    assert gateway.device_specs == {}


async def test_device_is_added_with_its_additional_entities(gateway: Gateway) -> None:
    """A subentry stores every entity a device got because it reported it, and passes them on."""
    gateway.add_device(
        DEVICE,
        DEVICE_TYPES["EEP/A5-12-00"],
        additional_entities=["energy_level", "ch2_counter"],
    )

    spec = gateway.device_spec(DEVICE)
    assert spec is not None
    assert {"energy_level", "ch2_counter"} <= {e.id for e in spec.entities}


async def test_observation_of_a_device(
    gateway: Gateway, module: FakeESP3Module
) -> None:
    """Entities take the value of their observable from the observations of their entity."""
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    gateway.add_device(DEVICE, DEVICE_TYPES["EEP/A5-02-05"])

    # A5-02-05: DB1 = 255 - temperature * 255 / 40, DB0.3 = data telegram
    module.receive(ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("00008008"), DEVICE))
    await settle()

    (observation,) = [o for o in observations if o.entity == "temperature"]
    assert observation.device == DEVICE
    assert observation.values[Observable.TEMPERATURE] == pytest.approx(
        40 - 128 * 40 / 255
    )


async def test_entity_added_from_a_signal_telegram(
    gateway: Gateway, module: FakeESP3Module
) -> None:
    """__init__.py stores an entity a device gets later, and sets it up with the reading."""
    added: list[tuple] = []
    observations: list[Observation] = []
    gateway.add_device_entity_added_callback(lambda *args: added.append(args))
    gateway.add_observation_callback(observations.append)
    gateway.add_device(DEVICE, DEVICE_TYPES["EEP/D2-14-41"])

    # MID 0x06 (energy status), 34 %
    module.receive(ERP1Telegram(RORG.RORG_SIGNAL, bytes.fromhex("0622"), DEVICE, 0x80))
    await settle()

    ((address, entity, reading),) = added
    assert address == DEVICE
    assert entity.id == "energy_level"
    assert reading.values == {Observable.ENERGY_LEVEL: 34.0}
    (observation,) = [o for o in observations if o.entity == "energy_level"]
    assert observation.device == DEVICE
    assert observation.values == {Observable.ENERGY_LEVEL: 34.0}


# --- senders (config_flow.py, entity.py)


async def test_sender_slots(gateway: Gateway) -> None:
    """A slot is the offset of a sender from the base ID; a used one lists its device."""
    sender = BaseAddress(int(BASE_ID) + 5)

    assert gateway.base_id == BASE_ID
    assert gateway.version_info is not None
    assert gateway.version_info.eurid == MODULE_EURID
    slots = gateway.sender_slots
    assert MODULE_EURID in slots
    assert sender in slots
    assert slots[sender] == []

    gateway.add_device(DEVICE, DEVICE_TYPES["ELTAKO/FSR61"], sender=sender)

    assert gateway.sender_slots[sender] == [DEVICE]


async def test_is_connected(module: FakeESP3Module) -> None:
    """Entities are available while the gateway is connected."""
    gateway = Gateway(port="/dev/null", protocol=SerialProtocol.ESP3)
    await gateway.start()
    assert gateway.is_connected
    await gateway.stop()
    assert not gateway.is_connected


# --- commands (entity.py, button.py, light.py, switch.py)


@pytest.mark.parametrize(
    ("instruction", "action"),
    [
        (CentralDim(dim_value=50, entity_id="light"), Action.CENTRAL_DIM),
        (CentralDimOff(entity_id="light"), Action.CENTRAL_DIM_OFF),
        (
            CentralSwitch(switch_on=True, entity_id="switch"),
            Action.CENTRAL_SWITCH,
        ),
        (
            SetSwitchOutput(output_value=100, entity_id="ch1_switch"),
            Action.SET_SWITCH_OUTPUT,
        ),
        (LearnTelegram(), Action.LEARN_TELEGRAM),
    ],
)
def test_instructions(instruction, action: Action) -> None:
    """The platforms build instructions with these arguments; entity.py logs their action."""
    assert instruction.action is action


@pytest.mark.parametrize(
    ("radio_response", "taken"),
    [(ResponseCode.OK, True), (ResponseCode.ERROR, False)],
)
async def test_send_command_result(
    gateway: Gateway,
    module: FakeESP3Module,
    radio_response: ResponseCode,
    taken: bool,
) -> None:
    """entity.py counts a command as sent if the module answered it with OK."""
    module.radio_response = radio_response
    gateway.add_device(
        DEVICE, DEVICE_TYPES["ELTAKO/FSR61"], sender=BaseAddress(int(BASE_ID) + 5)
    )

    result = await gateway.send_instruction(DEVICE, LearnTelegram())

    assert result.response is not None
    assert (result.response.return_code is ResponseCode.OK) is taken


async def test_send_command_to_an_unknown_device_raises_value_error(
    gateway: Gateway,
) -> None:
    """entity.py catches ValueError and ConnectionError."""
    with pytest.raises(ValueError):
        await gateway.send_instruction(DEVICE, LearnTelegram())


# --- old names, which the branch still uses


def test_instructable_is_the_old_name_of_action() -> None:
    """const.py, config_flow.py and switch.py import it."""
    with pytest.warns(DeprecationWarning, match="use Action"):
        assert importlib.import_module("enocean_async").Instructable is Action


def test_unknown_name_in_the_package() -> None:
    """Only the old names are looked up."""
    with pytest.raises(AttributeError, match="no attribute 'Unknown'"):
        _ = importlib.import_module("enocean_async").Unknown


async def test_send_command_is_the_old_name_of_send_instruction(
    gateway: Gateway, module: FakeESP3Module
) -> None:
    """entity.py calls it with positional arguments, others may name them."""
    sender = BaseAddress(int(BASE_ID) + 5)
    gateway.add_device(DEVICE, DEVICE_TYPES["ELTAKO/FSR61"])
    with pytest.warns(DeprecationWarning, match="use send_instruction"):
        first = await gateway.send_command(DEVICE, LearnTelegram())
    with pytest.warns(DeprecationWarning, match="use send_instruction"):
        second = await gateway.send_command(
            destination=DEVICE, command=LearnTelegram(), sender=sender
        )
    assert first.confirmed
    assert second.confirmed
    assert module.sent_telegrams[-1].sender == sender


async def test_gateway_command_is_the_old_name_of_send_gateway_instruction(
    gateway: Gateway,
) -> None:
    with (
        pytest.warns(DeprecationWarning, match="use send_gateway_instruction"),
        pytest.raises(ValueError, match="not supported"),
    ):
        await gateway.gateway_command(LearnTelegram())
