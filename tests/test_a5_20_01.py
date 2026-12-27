"""Tests for A5-20-01 (battery powered valve actuator): status, command, and the answer on receipt."""

import asyncio

from fake_esp3 import FakeESP3Module, settle
import pytest

from enocean_async import (
    EEP,
    EURID,
    BaseAddress,
    Gateway,
    SetValvePosition,
    SetValveService,
    SetValveSetpoint,
)
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.device_type import DeviceType
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.entity import EntityType
from enocean_async.semantics.instructable import Instructable
from enocean_async.semantics.instructions import INSTRUCTION_FOR

A5_20_01 = EEP("A5-20-01")
SPEC = EEP_SPECIFICATIONS[A5_20_01]
HANDLER = EEPHandler(SPEC)
VALVE = EURID("01:02:03:04")
SENDER = BaseAddress("FF:80:12:81")

# Telegrams captured from an Eltako FKS-SV
TEACH_IN = (
    "80086280"  # A5-20-01 of the manufacturer 0x062, as the valve announces itself
)
AT_100 = "64309508"
AT_50 = "32309508"


def status(data: str) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), VALVE)


def command(position: int) -> bytes:
    message = SPEC.encoders[Instructable.SET_VALVE_POSITION](
        SetValvePosition(position=position), {}
    )
    message.sender = SENDER
    return HANDLER.encode(message).telegram_data


# --- profile -------------------------------------------------------------------------------


def test_captured_status_is_decoded():
    decoded = {k: v.value for k, v in HANDLER.decode(status(AT_50)).decoded.items()}

    assert decoded["CV"] == 50
    assert (decoded["ES"], decoded["BCAP"], decoded["ENIE"]) == (
        "True",
        "False",
        "False",
    )
    assert decoded["TMP"] == pytest.approx(23.37, abs=0.01)


@pytest.mark.parametrize(
    ("position", "data"),
    # the commands an FKS-SV took and moved to, as captured
    [(0, "00000008"), (50, "32000008"), (100, "64000008")],
)
def test_valve_position_is_encoded(position: int, data: str):
    assert command(position).hex() == data


@pytest.mark.parametrize(
    ("position", "reason"),
    [
        (-1, "position must be 0–100, got -1"),
        (101, "position must be 0–100, got 101"),
        (50.5, "position must be 0–100, got 50.5"),
        (True, "position must be 0–100, got True"),
    ],
)
def test_wrong_valve_position_is_refused(position, reason: str):
    with pytest.raises(ValueError, match=reason):
        command(position)


def setpoint(setpoint: float, room: float) -> bytes:
    message = SPEC.encoders[Instructable.SET_VALVE_SETPOINT](
        SetValveSetpoint(setpoint=setpoint, room_temperature=room), {}
    )
    message.sender = SENDER
    return HANDLER.encode(message).telegram_data


@pytest.mark.parametrize(
    ("setpoint_c", "room_c", "data"),
    [
        # the commands of the experiment with an FKS-SV (set point 30 °C): it closed, opened, closed
        pytest.param(30, 40, "bf000408", id="room_40_closes"),
        pytest.param(30, 15, "bf9f0408", id="room_15_opens"),
        pytest.param(30, 35, "bf200408", id="room_35_closes"),
        pytest.param(0, 0, "00ff0408", id="lowest"),
        pytest.param(40, 40, "ff000408", id="highest"),
        pytest.param(21.5, 20.3, "897e0408", id="fractions"),
    ],
)
def test_set_point_is_encoded_with_the_inverted_room_temperature(
    setpoint_c: float, room_c: float, data: str
):
    assert setpoint(setpoint_c, room_c).hex() == data


@pytest.mark.parametrize(
    ("setpoint_c", "room_c", "reason"),
    [
        (40.1, 20, "setpoint must be a number from 0 to 40, got 40.1"),
        (-1, 20, "setpoint must be a number from 0 to 40, got -1"),
        (21, 41, "room_temperature must be a number from 0 to 40, got 41"),
        (21, -0.5, "room_temperature must be a number from 0 to 40, got -0.5"),
        (float("nan"), 20, "setpoint must be a number from 0 to 40, got nan"),
        (float("inf"), 20, "setpoint must be a number from 0 to 40, got inf"),
        (21, float("-inf"), "room_temperature must be a number from 0 to 40, got -inf"),
        (21, None, "room_temperature must be a number from 0 to 40, got None"),
        (True, 20, "setpoint must be a number from 0 to 40, got True"),
    ],
)
def test_wrong_set_point_or_room_temperature_is_refused(
    setpoint_c, room_c, reason: str
):
    with pytest.raises(ValueError, match=reason):
        setpoint(setpoint_c, room_c)


def encoded(instruction) -> str:
    message = SPEC.encoders[instruction.action](instruction, {})
    message.sender = SENDER
    return HANDLER.encode(message).telegram_data.hex()


@pytest.mark.parametrize(
    ("instruction", "data"),
    [
        # sent to an FKS-SV in the capture: inverted 60 % went to 40 %; summer mode was taken;
        # service with mounting position, close and initialisation as in its part 10
        pytest.param(
            SetValvePosition(position=60, inverted=True), "3c000208", id="inverted"
        ),
        pytest.param(
            SetValvePosition(position=100, summer_mode=True), "64000808", id="summer"
        ),
        pytest.param(
            SetValveService(position=50, mounting_position=True),
            "32002108",
            id="mounting",
        ),
        pytest.param(SetValveService(position=100, close=True), "64001108", id="close"),
        pytest.param(
            SetValveService(position=50, run_init=True), "32008108", id="run_init"
        ),
        # from the bits of the EEP and Eltako's sheet only, not sent to a device
        pytest.param(
            SetValveSetpoint(
                setpoint=30, room_temperature=35, summer_mode=True, inverted=True
            ),
            "bf200e08",
            id="set_point_summer_inverted",
        ),
        pytest.param(
            SetValveService(position=40), "28000108", id="service_position_40"
        ),
    ],
)
def test_options_and_service_are_encoded(instruction, data: str):
    assert encoded(instruction) == data


@pytest.mark.parametrize(
    ("instruction", "values", "reason"),
    [
        (SetValvePosition, {"summer_mode": 1}, "summer_mode must be True or False"),
        (SetValvePosition, {"inverted": "yes"}, "inverted must be True or False"),
        (SetValveService, {"close": None}, "close must be True or False"),
        (
            SetValveService,
            {"mounting_position": 0},
            "mounting_position must be True or False",
        ),
        (SetValveService, {"run_init": "no"}, "run_init must be True or False"),
        (
            SetValveSetpoint,
            {"room_temperature": 20, "summer_mode": 1},
            "summer_mode must be True or False",
        ),
        (
            SetValveSetpoint,
            {"room_temperature": 20, "inverted": 0},
            "inverted must be True or False",
        ),
        (SetValveService, {"position": 101}, "position must be 0–100"),
        (SetValveService, {"position": 12.5}, "position must be 0–100"),
    ],
)
def test_wrong_option_or_service_is_refused(instruction, values: dict, reason: str):
    first = "setpoint" if instruction is SetValveSetpoint else "position"
    with pytest.raises(ValueError, match=reason):
        instruction(**{first: 21 if first == "setpoint" else 50, **values})


def test_service_entity_is_a_trigger():
    entities = {e.id: e for e in SPEC.entities}

    assert entities["valve_service"].entity_type == EntityType.TRIGGER
    assert entities["valve_service"].actions == frozenset(
        {Instructable.SET_VALVE_SERVICE}
    )
    assert INSTRUCTION_FOR[Instructable.SET_VALVE_SERVICE] is SetValveService


def test_climate_entity_takes_the_set_point():
    entities = {e.id: e for e in SPEC.entities}

    assert entities["climate"].entity_type == EntityType.CLIMATE
    assert entities["climate"].actions == frozenset({Instructable.SET_VALVE_SETPOINT})
    assert entities["climate"].observables == frozenset()
    assert INSTRUCTION_FOR[Instructable.SET_VALVE_SETPOINT] is SetValveSetpoint


def test_valve_position_entity_is_a_valve():
    entities = {e.id: e for e in SPEC.entities}

    assert entities["valve_position"].entity_type == EntityType.VALVE
    assert entities["valve_position"].actions == frozenset(
        {Instructable.SET_VALVE_POSITION}
    )
    assert entities["temperature"].entity_type == EntityType.SENSOR
    assert INSTRUCTION_FOR[Instructable.SET_VALVE_POSITION] is SetValvePosition


def test_profile_listens_only_after_sending():
    assert SPEC.listens_only_after_sending
    assert not EEP_SPECIFICATIONS[EEP("A5-38-08")].listens_only_after_sending


# --- the gateway's answer ------------------------------------------------------------------


@pytest.fixture
def gateway(gateway: Gateway) -> Gateway:
    """The shared gateway, with the valve."""
    gateway.add_device(VALVE, DeviceType.generic(A5_20_01), sender=SENDER)
    return gateway


@pytest.fixture
async def learning(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    await gateway.start_learning(timeout=5)
    yield gateway
    await gateway.stop()


def sent(module: FakeESP3Module) -> list[tuple[str, str, str]]:
    return [
        (str(t.sender), str(t.destination), t.telegram_data.hex())
        for t in module.sent_telegrams
    ]


async def receive(module: FakeESP3Module, data: str) -> None:
    module.receive(status(data))
    await settle()


async def test_command_is_kept_and_sent_as_the_answer_to_each_status(gateway, module):
    result = await gateway.send_command(VALVE, SetValvePosition(position=50))

    assert (result.response, result.duration_ms) == (None, None)
    assert module.sent_telegrams == []

    await receive(module, AT_100)
    await receive(module, AT_50)

    answer = (str(SENDER), str(VALVE), "32000008")
    assert sent(module) == [answer, answer]


async def test_a_new_command_replaces_the_kept_one(gateway, module):
    await gateway.send_command(VALVE, SetValvePosition(position=50))
    await gateway.send_command(VALVE, SetValvePosition(position=100))

    await receive(module, AT_50)

    assert sent(module) == [(str(SENDER), str(VALVE), "64000008")]


async def test_set_point_is_kept_and_replaces_a_valve_position(gateway, module):
    await gateway.send_command(VALVE, SetValvePosition(position=50))
    await gateway.send_command(
        VALVE, SetValveSetpoint(setpoint=30, room_temperature=15)
    )

    await receive(module, AT_100)

    assert sent(module) == [(str(SENDER), str(VALVE), "bf9f0408")]


async def test_valve_position_replaces_a_kept_set_point(gateway, module):
    await gateway.send_command(
        VALVE, SetValveSetpoint(setpoint=30, room_temperature=15)
    )
    await gateway.send_command(VALVE, SetValvePosition(position=100))

    await receive(module, AT_50)

    assert sent(module) == [(str(SENDER), str(VALVE), "64000008")]


async def test_wrong_command_is_refused_and_not_kept(gateway, module):
    with pytest.raises(ValueError, match="position must be 0–100"):
        await gateway.send_command(VALVE, SetValvePosition(position=101))

    await receive(module, AT_100)

    assert module.sent_telegrams == []


async def test_status_without_a_kept_command_is_not_answered(gateway, module):
    await receive(module, AT_100)

    assert module.sent_telegrams == []


async def test_telegram_of_another_rorg_is_not_answered(gateway, module):
    await gateway.send_command(VALVE, SetValvePosition(position=50))

    # one of the two VLD telegrams an FKS-SV sends after its teach-in request
    module.receive(
        ERP1Telegram(
            RORG.RORG_VLD, bytes.fromhex("620164143C328C640A00000A00"), VALVE, 0x03
        )
    )
    await settle()

    assert module.sent_telegrams == []


async def test_telegram_that_cannot_be_decoded_is_answered_too(gateway, module):
    await gateway.send_command(VALVE, SetValvePosition(position=50))
    handlers = gateway._Gateway__eep_handlers

    class Failing:
        def __call__(self, *_):
            raise ValueError("cannot decode")

        def encode(self, message):
            return HANDLER.encode(message)

    handlers[A5_20_01] = Failing()
    await receive(module, AT_100)

    assert sent(module) == [(str(SENDER), str(VALVE), "32000008")]


async def test_device_removed_and_added_again_has_no_kept_command(gateway, module):
    await gateway.send_command(VALVE, SetValvePosition(position=50))
    gateway.remove_device(VALVE)
    gateway.add_device(VALVE, DeviceType.generic(A5_20_01), sender=SENDER)

    await receive(module, AT_100)

    assert module.sent_telegrams == []


async def test_answer_uses_the_sender_the_device_has_when_it_is_answered(
    gateway, module
):
    await gateway.send_command(VALVE, SetValvePosition(position=50))
    gateway.remove_device(VALVE)
    other = BaseAddress("FF:80:12:85")
    gateway.add_device(VALVE, DeviceType.generic(A5_20_01), sender=other)
    await gateway.send_command(VALVE, SetValvePosition(position=50))

    await receive(module, AT_100)

    assert sent(module) == [(str(other), str(VALVE), "32000008")]


async def test_sender_kept_with_a_command_moves_with_the_base_id(gateway, module):
    """The module refuses to send from the old base ID: the kept sender keeps its slot, 3."""
    await gateway.send_command(
        VALVE, SetValvePosition(position=50), sender=BaseAddress("FF:80:12:83")
    )

    await gateway.change_base_id(BaseAddress("FF:90:00:00"), safety_flag=0x7B)
    await receive(module, AT_100)

    assert sent(module) == [("FF:90:00:03", str(VALVE), "32000008")]


async def test_command_for_another_device_is_still_sent_at_once(gateway, module):
    relay = EURID("01:02:03:05")
    gateway.add_device(relay, DeviceType.generic(EEP("D2-01-00")))

    result = await gateway.send_command(
        relay, INSTRUCTION_FOR[Instructable.QUERY_ACTUATOR_STATUS]()
    )

    assert result.response is not None
    assert len(module.sent_telegrams) == 1


# --- teach-in ------------------------------------------------------------------------------


async def test_captured_teach_in_is_answered_and_commands_come_from_that_sender(
    learning, module
):
    taught_in: list[tuple[EURID | BaseAddress, EEP]] = []
    learning.add_device_taught_in_callback(lambda a, e: taught_in.append((a, e)))

    await receive(module, TEACH_IN)
    await learning.send_command(VALVE, SetValvePosition(position=50))
    await receive(module, AT_100)

    assert taught_in == [(VALVE, A5_20_01)]
    (response_sender, _, response), (answer_sender, destination, answer) = sent(module)
    # the query echoed with the learn status "response" (DB0 0xF0)
    assert response == "800862f0"
    assert (answer_sender, destination, answer) == (
        response_sender,
        str(VALVE),
        "32000008",
    )


async def test_captured_teach_in_keeps_the_fks_sv_of_the_catalog(learning, module):
    """The FKS-SV teaches in with the manufacturer ID 0x062, not Eltako's: the product stays."""
    learning.add_device(VALVE, DEVICE_TYPES["ELTAKO/FKS-SV"])

    await receive(module, TEACH_IN)

    assert learning.device_spec(VALVE).device_type.id == "ELTAKO/FKS-SV"
    assert [data for _, _, data in sent(module)] == ["800862f0"]


async def test_teach_in_of_a_registered_valve_is_answered_with_its_sender(
    learning, module
):
    # a valve added before, e.g. from a configuration, without a sender of its own
    learning.add_device(VALVE, DeviceType.generic(A5_20_01))
    # kept before the teach-in: encoded when answering, with the sender the device has then
    await learning.send_command(VALVE, SetValvePosition(position=100))

    await receive(module, TEACH_IN)
    await receive(module, AT_50)

    (response_sender, _, response), (answer_sender, _, answer) = sent(module)
    assert response == "800862f0"
    assert response_sender.startswith("FF:80:12:")
    assert response_sender != "FF:80:12:80"  # a slot of its own, not the base ID
    assert (answer_sender, answer) == (response_sender, "64000008")


async def test_re_teach_in_with_another_profile_drops_the_kept_command(
    learning, module
):
    learning.add_device(VALVE, DeviceType.generic(A5_20_01), sender=SENDER)
    await learning.send_command(VALVE, SetValvePosition(position=50))

    # the same sender now announces A5-04-02 (temperature and humidity), then A5-20-01 again
    await receive(module, "10100D87")
    await receive(module, TEACH_IN)
    await receive(module, AT_100)

    assert [data for _, _, data in sent(module)] == ["10100df0", "800862f0"]


async def test_a_later_change_of_the_callers_command_does_not_change_the_kept_one(
    gateway, module
):
    position = SetValvePosition(position=50)
    await gateway.send_command(VALVE, position)
    position.position = 100

    await receive(module, AT_100)

    assert sent(module) == [(str(SENDER), str(VALVE), "32000008")]


async def test_telegrams_while_an_answer_is_queued_get_no_answer_of_their_own(
    gateway, module
):
    """Telegrams naming the valve as sender, e.g. forged ones, must not queue a send each."""
    await gateway.send_command(VALVE, SetValvePosition(position=50))
    # the module takes an answer only after a while, so that it is still being sent
    module.radio_response_delay = 0.05

    for _ in range(20):
        await receive(module, AT_100)
    await asyncio.sleep(0.1)
    assert len(module.sent_telegrams) == 1

    # once it is out, the next telegram is answered again
    await receive(module, AT_50)
    assert len(module.sent_telegrams) == 2


async def test_new_command_while_an_answer_is_in_flight_queues_no_second_one(
    gateway, module
):
    await gateway.send_command(VALVE, SetValvePosition(position=50))
    module.radio_response_delay = 0.05
    await receive(module, AT_100)

    # replaced while the first answer is still being sent
    await gateway.send_command(VALVE, SetValvePosition(position=100))
    await receive(module, AT_100)
    await asyncio.sleep(0.1)
    assert sent(module) == [(str(SENDER), str(VALVE), "32000008")]

    # the next telegram gets the new command
    await receive(module, AT_50)
    assert sent(module)[-1] == (str(SENDER), str(VALVE), "64000008")
