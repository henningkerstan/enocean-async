"""Tests for SIGNAL telegrams: what a device tells about itself beside the telegrams of its EEP."""

from fake_esp3 import FakeESP3Module, settle
import pytest

from enocean_async import (
    EEP,
    EURID,
    DeviceType,
    EntityCategory,
    Gateway,
    Observable,
    Observation,
    ObservationSource,
)
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.protocol.erp1.errors import ERP1ParseError
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.signal import SignalMID, SignalMessage
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.esp3.packet import ESP3Packet, ESP3PacketType
from enocean_async.semantics.signal import SIGNAL_ENTITIES, signal_reading

SENSOR = EURID("01:23:45:67")
SENSOR_TYPE = DeviceType.generic(EEP("D2-14-41"))

# As an Eltako FMS55ESB sent them: its energy status, 34 % and half an hour later 47 %
ENERGY_34 = "0622"
ENERGY_47 = "062F"


def signal(data: str, sender: EURID = SENSOR) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_SIGNAL, bytes.fromhex(data), sender, 0x80)


def reading(data: str):
    return signal_reading(SignalMessage.from_erp1(signal(data)))


def radio_packet(data_bytes: int) -> ESP3Packet:
    """A SIGNAL telegram with the given number of data bytes, as a module hands it over."""
    data = bytes([RORG.RORG_SIGNAL]) + bytes(data_bytes) + bytes(SENSOR.bytelist)
    return ESP3Packet(ESP3PacketType.RADIO_ERP1, data + b"\x80", b"")


# ---------------------------------------------------------------------------
# The telegram
# ---------------------------------------------------------------------------


def test_signal_telegram_passes_through_esp3():
    telegram = ERP1Telegram.from_esp3(signal(ENERGY_34).to_esp3())

    assert telegram.rorg == RORG.RORG_SIGNAL
    assert telegram.telegram_data == bytes.fromhex(ENERGY_34)


@pytest.mark.parametrize("data_bytes", [1, 14])
def test_signal_telegram_has_one_to_fourteen_data_bytes(data_bytes: int):
    telegram = ERP1Telegram.from_esp3(radio_packet(data_bytes))

    assert len(telegram.telegram_data) == data_bytes


@pytest.mark.parametrize("data_bytes", [0, 15])
def test_signal_telegram_with_no_or_too_many_data_bytes_is_refused(data_bytes: int):
    with pytest.raises(ERP1ParseError):
        ERP1Telegram.from_esp3(radio_packet(data_bytes))


def test_message_indexes_are_those_of_the_specification():
    assert {mid.name: mid.value for mid in SignalMID} == {
        "SMART_ACK_MAILBOX_EMPTY": 0x01,
        "SMART_ACK_MAILBOX_DOES_NOT_EXIST": 0x02,
        "SMART_ACK_RESET": 0x03,
        "TRIGGER_STATUS_MESSAGE": 0x04,
        "LAST_UNICAST_MESSAGE_ACKNOWLEDGE": 0x05,
        "ENERGY_STATUS": 0x06,
        "REVISION": 0x07,
        "HEARTBEAT": 0x08,
        "RX_WINDOW_OPEN": 0x09,
        "RX_CHANNEL_QUALITY": 0x0A,
        "DUTY_CYCLE_STATUS": 0x0B,
        "CONFIGURATION_CHANGED": 0x0C,
        "HARVESTER_ENERGY_DELIVERY": 0x0D,
        "TX_MODE_OFF": 0x0E,
        "TX_MODE_ON": 0x0F,
        "BACKUP_BATTERY_STATUS": 0x10,
        "LEARN_MODE_STATUS": 0x11,
        "PRODUCT_ID": 0x12,
        "DATE_AND_TIME": 0x13,
    }


def test_message_has_its_index_and_data():
    message = SignalMessage.from_erp1(signal(ENERGY_34))

    assert message.mid is SignalMID.ENERGY_STATUS
    assert message.data == b"\x22"
    assert message.sender == SENSOR


def test_message_index_the_specification_does_not_define_is_kept_as_a_number():
    message = SignalMessage.from_erp1(signal("7F01"))

    assert message.mid == 0x7F
    assert not isinstance(message.mid, SignalMID)


@pytest.mark.parametrize(
    "telegram",
    [
        pytest.param(
            ERP1Telegram(RORG.RORG_VLD, bytes.fromhex(ENERGY_34), SENSOR),
            id="another_rorg",
        ),
        pytest.param(ERP1Telegram(RORG.RORG_SIGNAL, b"", SENSOR), id="no_data"),
    ],
)
def test_message_is_not_read_from_what_is_no_signal_telegram(telegram):
    with pytest.raises(ValueError):
        SignalMessage.from_erp1(telegram)


# ---------------------------------------------------------------------------
# The readings
# ---------------------------------------------------------------------------

ENERGY = Observable.ENERGY_LEVEL
BATTERY = Observable.BACKUP_BATTERY_LEVEL
HARVESTER = Observable.HARVESTER_ENERGY


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(ENERGY_34, (ENERGY, 34.0), id="energy_captured"),
        pytest.param("0664", (ENERGY, 100.0), id="energy_full"),
        # 0: the last message of a device that loses power
        pytest.param("0600", (ENERGY, 0.0), id="energy_power_loss"),
        pytest.param("1000", (BATTERY, 0.0), id="battery_empty"),
        pytest.param("1064", (BATTERY, 100.0), id="battery_full"),
        pytest.param("0D00", (HARVESTER, "very_good"), id="harvester_best"),
        pytest.param("0D02", (HARVESTER, "average"), id="harvester_middle"),
        pytest.param("0D04", (HARVESTER, "very_bad"), id="harvester_worst"),
    ],
)
def test_reading_of_a_signal_message(data: str, expected):
    assert reading(data) == expected


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("0665", id="energy_reserved"),
        pytest.param("06FF", id="energy_reserved_top"),
        pytest.param("1065", id="battery_reserved"),
        pytest.param("10FE", id="battery_reserved_top"),
        pytest.param("10FF", id="no_backup_battery_detected"),
        pytest.param("0D05", id="harvester_reserved"),
        pytest.param("0D0F", id="harvester_reserved_top"),
        # the four high bits are not used; before V3.3 the value was there
        pytest.param("0D20", id="harvester_value_in_the_unused_bits"),
        pytest.param("06", id="energy_without_its_value"),
        pytest.param("0E", id="tx_mode_off_has_no_reading"),
        pytest.param("0701020304", id="revision_has_no_reading"),
        pytest.param("7F22", id="undefined_message_index"),
    ],
)
def test_signal_message_without_a_reading(data: str):
    assert reading(data) is None


def test_entities_of_the_readings_are_diagnostic():
    assert list(SIGNAL_ENTITIES) == [
        "energy_level",
        "backup_battery_level",
        "harvester_energy",
    ]
    for entity_id, entity in SIGNAL_ENTITIES.items():
        assert entity.id == entity_id
        assert entity.category is EntityCategory.DIAGNOSTIC


def test_readings_have_their_units_and_steps():
    assert ENERGY.unit == "%"
    assert BATTERY.unit == "%"
    assert HARVESTER.possible_values == [reading(f"0D0{step}")[1] for step in range(5)]


def test_no_eep_has_an_entity_named_like_a_reading_of_a_signal_telegram():
    eep_entity_ids = {
        entity.id for spec in EEP_SPECIFICATIONS.values() for entity in spec.entities
    }

    assert eep_entity_ids.isdisjoint(SIGNAL_ENTITIES)


# ---------------------------------------------------------------------------
# The gateway: a device has a reading from the first time it reports it
# ---------------------------------------------------------------------------


class Listener:
    """Collects what the gateway reports, in the order it reports it."""

    def __init__(self, gateway: Gateway) -> None:
        self.events: list[tuple] = []
        self.added: list[Observation] = []
        self.observed: list[Observation] = []
        gateway.add_device_entity_added_callback(self.__added)
        gateway.add_observation_callback(self.__observed)

    def __added(self, address, entity, observation: Observation) -> None:
        self.added.append(observation)
        self.events.append(("added", address, entity.id, observation.values))

    def __observed(self, observation: Observation) -> None:
        if observation.entity in SIGNAL_ENTITIES:
            self.observed.append(observation)
            self.events.append((observation.entity, observation.values))


def entity_ids(gateway: Gateway, address: EURID = SENSOR) -> list[str]:
    return [entity.id for entity in gateway.device_spec(address).entities]


async def test_first_report_adds_the_entity_then_gives_the_reading(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(SENSOR, SENSOR_TYPE)
    listener = Listener(gateway)
    assert "energy_level" not in entity_ids(gateway)

    module.receive(signal(ENERGY_34))
    await settle()

    # the reading comes with the entity, and then as an Observation
    assert listener.events == [
        ("added", SENSOR, "energy_level", {ENERGY: 34.0}),
        ("energy_level", {ENERGY: 34.0}),
    ]
    assert listener.added[0] is listener.observed[0]
    assert listener.observed[0].device == SENSOR
    entities = gateway.device_spec(SENSOR).entities
    assert entities.count(SIGNAL_ENTITIES["energy_level"]) == 1


async def test_later_reports_give_the_reading_only(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(SENSOR, SENSOR_TYPE)
    listener = Listener(gateway)

    module.receive(signal(ENERGY_34))
    module.receive(signal(ENERGY_47))
    await settle()

    assert listener.events == [
        ("added", SENSOR, "energy_level", {ENERGY: 34.0}),
        ("energy_level", {ENERGY: 34.0}),
        ("energy_level", {ENERGY: 47.0}),
    ]


async def test_each_kind_of_reading_adds_its_own_entity(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(SENSOR, SENSOR_TYPE)
    listener = Listener(gateway)

    module.receive(signal(ENERGY_34))
    module.receive(signal("1050"))
    module.receive(signal("0D01"))
    await settle()

    assert listener.events == [
        ("added", SENSOR, "energy_level", {ENERGY: 34.0}),
        ("energy_level", {ENERGY: 34.0}),
        ("added", SENSOR, "backup_battery_level", {BATTERY: 80.0}),
        ("backup_battery_level", {BATTERY: 80.0}),
        ("added", SENSOR, "harvester_energy", {HARVESTER: "good"}),
        ("harvester_energy", {HARVESTER: "good"}),
    ]
    # after the entities of the EEP, before the metadata
    ids = entity_ids(gateway)
    assert ids[ids.index("energy_level") :][:4] == [
        "energy_level",
        "backup_battery_level",
        "harvester_energy",
        "rssi",
    ]


async def test_entities_given_when_the_device_is_added_are_there_from_the_start(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(SENSOR, SENSOR_TYPE, additional_entities=["energy_level"])
    listener = Listener(gateway)
    assert "energy_level" in entity_ids(gateway)

    module.receive(signal(ENERGY_34))
    await settle()

    assert listener.events == [("energy_level", {ENERGY: 34.0})]


async def test_unknown_entity_given_when_the_device_is_added_is_ignored(
    gateway: Gateway, caplog: pytest.LogCaptureFixture
):
    gateway.add_device(
        SENSOR, SENSOR_TYPE, additional_entities=["energy_level", "moon_phase"]
    )

    assert gateway._Gateway__devices[SENSOR].additional_entities == {"energy_level"}
    assert "moon_phase" not in entity_ids(gateway)
    assert "energy_level" in entity_ids(gateway)
    assert "moon_phase" in caplog.text


async def test_signal_entities_still_work_but_are_deprecated(gateway: Gateway):
    with pytest.deprecated_call(match="additional_entities"):
        gateway.add_device(SENSOR, SENSOR_TYPE, signal_entities=["energy_level"])

    assert "energy_level" in entity_ids(gateway)
    device = gateway._Gateway__devices[SENSOR]
    with pytest.deprecated_call(match="additional_entities"):
        assert device.signal_entities == {"energy_level"}


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("10FF", id="no_backup_battery_detected"),
        pytest.param("0665", id="reserved_value"),
        pytest.param("0E", id="message_without_a_reading"),
    ],
)
async def test_message_without_a_reading_adds_no_entity(
    gateway: Gateway, module: FakeESP3Module, data: str
):
    gateway.add_device(SENSOR, SENSOR_TYPE)
    listener = Listener(gateway)
    before = entity_ids(gateway)

    module.receive(signal(data))
    await settle()

    assert listener.events == []
    assert entity_ids(gateway) == before


async def test_signal_telegram_of_an_unregistered_sender_reaches_its_callback_only(
    gateway: Gateway, module: FakeESP3Module
):
    listener = Listener(gateway)
    messages: list[SignalMessage] = []
    observations: list[Observation] = []
    eep_messages: list = []
    failures: list[str] = []
    gateway.add_signal_received_callback(messages.append)
    gateway.add_observation_callback(observations.append)
    gateway.add_eep_message_received_callback(eep_messages.append)
    gateway.add_parsing_failed_callback(failures.append)

    module.receive(signal(ENERGY_34))
    # also a message that carries no reading
    module.receive(signal("0E"))
    await settle()

    assert [(message.mid, message.data) for message in messages] == [
        (SignalMID.ENERGY_STATUS, b"\x22"),
        (SignalMID.TX_MODE_OFF, b""),
    ]
    assert listener.events == []
    assert [o for o in observations if o.device == SENSOR] == []
    assert eep_messages == []
    assert failures == []


async def test_signal_telegram_counts_as_a_telegram_of_the_device(
    gateway: Gateway, module: FakeESP3Module
):
    # last seen and telegram count follow from it; no entity of the EEP does
    gateway.add_device(SENSOR, SENSOR_TYPE)
    observations: list[Observation] = []
    failures: list[str] = []
    gateway.add_observation_callback(observations.append)
    gateway.add_parsing_failed_callback(failures.append)

    module.receive(signal(ENERGY_34))
    await settle()

    reported = [o for o in observations if o.device == SENSOR and o.entity != "rssi"]
    assert [o.entity for o in reported] == [
        "energy_level",
        "last_seen",
        "telegram_count",
    ]
    assert reported[0].source is ObservationSource.TELEGRAM
    assert reported[2].values == {Observable.TELEGRAM_COUNT: 1}
    assert failures == []


async def test_signal_telegram_passes_the_gateway_as_every_telegram(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(SENSOR, SENSOR_TYPE)
    listener = Listener(gateway)
    stranger = EURID("01:23:45:68")
    telegrams: list[ERP1Telegram] = []
    new_devices: list[EURID] = []
    gateway.add_erp1_received_callback(telegrams.append)
    gateway.add_new_device_callback(new_devices.append)

    module.receive(signal(ENERGY_34))
    # the same telegram as a repeater sends it on: no second reading
    module.receive(
        ERP1Telegram(RORG.RORG_SIGNAL, bytes.fromhex(ENERGY_34), SENSOR, 0x81)
    )
    module.receive(signal(ENERGY_34, stranger))
    module.receive(signal(ENERGY_47, stranger))
    await settle()

    assert [telegram.sender for telegram in telegrams] == [SENSOR, stranger, stranger]
    assert new_devices == [stranger]
    assert [event[0] for event in listener.events] == ["added", "energy_level"]


async def test_device_with_an_eep_the_library_does_not_know_gets_no_reading(
    gateway: Gateway, module: FakeESP3Module
):
    # such a device has no device spec an entity could be added to
    unknown_eep = EEP("A5-11-01")
    assert unknown_eep not in EEP_SPECIFICATIONS
    gateway.add_device(SENSOR, DeviceType(None, "Unknown", unknown_eep))
    listener = Listener(gateway)
    failures: list[str] = []
    gateway.add_parsing_failed_callback(failures.append)

    module.receive(signal(ENERGY_34))
    await settle()

    assert listener.events == []
    assert gateway.device_spec(SENSOR) is None
    # as for every telegram of such a device
    assert len(failures) == 1
    assert "No EEP handler" in failures[0]


async def test_device_keeps_its_readings_when_a_teach_in_changes_its_eep(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(SENSOR, SENSOR_TYPE)
    module.receive(signal(ENERGY_34))
    await settle()
    await gateway.start_learning()

    # the 4BS teach-in of the same device set to A5-04-01
    module.receive(ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("10080B80"), SENSOR, 0x80))
    await settle()

    assert gateway.device_spec(SENSOR).eep == EEP("A5-04-01")
    assert "energy_level" in entity_ids(gateway)
