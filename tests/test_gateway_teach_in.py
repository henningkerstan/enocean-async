"""Tests for teach-in at the Gateway (module simulated on the serial level)."""

import asyncio

from fake_esp3 import BASE_ID, MODULE_EURID, FakeESP3Module
import pytest

from enocean_async import (
    EEP,
    EURID,
    BaseAddress,
    DeviceType,
    Gateway,
    LearningToggle,
    Observable,
    Observation,
)
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.esp3.response import ResponseCode
from enocean_async.semantics.instructions.central_command import CentralDimOff

SENSOR = EURID("01:23:45:67")


def teach_in_query(
    func: int, type_: int, manufacturer: Manufacturer, sender: EURID = SENSOR
) -> ERP1Telegram:
    """A 4BS teach-in telegram with EEP and manufacturer ID, as a sensor sends it."""
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes(4), sender)
    telegram.set_bitstring_raw_value(0, 6, func)
    telegram.set_bitstring_raw_value(6, 7, type_)
    telegram.set_bitstring_raw_value(13, 11, manufacturer.id)
    telegram.set_bitstring_raw_value(24, 1, 1)  # with EEP and manufacturer ID
    return telegram


@pytest.fixture
def taught_in(learning_gateway: Gateway) -> list[tuple[EURID, EEP]]:
    taught: list[tuple[EURID, EEP]] = []
    learning_gateway.add_device_taught_in_callback(
        lambda address, eep: taught.append((address, eep))
    )
    return taught


async def settle() -> None:
    """Let the gateway dispatch its callbacks and send its teach-in response."""
    await asyncio.sleep(0.05)


async def test_manufacturer_specific_eep_is_used_if_supported(module, taught_in):
    module.receive(teach_in_query(0x06, 0x01, Manufacturer.ELTAKO))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-06-01.ELTAKO"))]


@pytest.mark.parametrize(
    "manufacturer", [Manufacturer.THERMOKON, Manufacturer.ELTAKO, Manufacturer.RESERVED]
)
async def test_generic_eep_is_used_if_manufacturer_specific_eep_is_not_supported(
    module, taught_in, manufacturer
):
    module.receive(teach_in_query(0x04, 0x02, manufacturer))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-04-02"))]


async def test_teach_in_response_echoes_eep_and_manufacturer_of_the_query(
    module, taught_in
):
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.THERMOKON))
    await settle()

    assert len(module.sent_telegrams) == 1
    response = module.sent_telegrams[0]
    assert response.bitstring_raw_value(0, 6) == 0x04
    assert response.bitstring_raw_value(6, 7) == 0x02
    assert response.bitstring_raw_value(13, 11) == Manufacturer.THERMOKON.id


async def test_repeated_teach_in_with_generic_fallback_registers_once(
    module, taught_in
):
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.THERMOKON))
    await settle()
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.THERMOKON))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-04-02"))]


async def test_re_teach_in_with_another_eep_is_reported(
    module, learning_gateway, taught_in
):
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.ELTAKO))
    await settle()
    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-04-02")), (SENSOR, EEP("A5-02-05"))]
    assert learning_gateway.device_spec(SENSOR).device_type.eep == EEP("A5-02-05")


@pytest.mark.parametrize(
    "manufacturer",
    [Manufacturer.ELTAKO, Manufacturer.RESERVED, Manufacturer.AFRISO_EURO_INDEX],
)
async def test_re_teach_in_with_the_base_eep_keeps_the_registered_variant(
    module, learning_gateway, taught_in, manufacturer
):
    """A variant is not carried on the wire, so the teach-in cannot name it."""
    variant = EEP("A5-30-03.ELTAKO.FSM60B")
    learning_gateway.add_device(address=SENSOR, device_type=DeviceType.generic(variant))

    module.receive(teach_in_query(0x30, 0x03, manufacturer))
    await settle()

    assert taught_in == []
    assert learning_gateway.device_spec(SENSOR).device_type.eep == variant


async def test_re_teach_in_with_an_eep_supported_only_as_the_variant_is_confirmed(
    module, learning_gateway, taught_in
):
    """The Eltako FSB's A5-3F-7F is supported only as its variant, not as a generic EEP."""
    variant = EEP("A5-3F-7F.ELTAKO.FSB")
    learning_gateway.add_device(address=SENSOR, device_type=DeviceType.generic(variant))

    module.receive(teach_in_query(0x3F, 0x7F, Manufacturer.ELTAKO))
    await settle()

    assert taught_in == []
    assert learning_gateway.device_spec(SENSOR).device_type.eep == variant
    assert len(module.sent_telegrams) == 1


async def test_re_teach_in_with_another_eep_replaces_a_registered_variant(
    module, learning_gateway, taught_in
):
    learning_gateway.add_device(
        address=SENSOR, device_type=DeviceType.generic(EEP("A5-30-03.ELTAKO.FSM60B"))
    )

    module.receive(teach_in_query(0x30, 0x01, Manufacturer.ELTAKO))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-30-01"))]
    assert learning_gateway.device_spec(SENSOR).device_type.eep == EEP("A5-30-01")


async def test_re_teach_in_with_another_eep_decodes_with_the_new_eep(
    module, learning_gateway
):
    """After a re-teach-in, telegrams are observed as the new EEP defines them, not the old one."""
    observations: list[Observation] = []
    learning_gateway.add_observation_callback(observations.append)

    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))  # temperature only
    await settle()
    module.receive(teach_in_query(0x04, 0x02, Manufacturer.ELTAKO))  # + humidity
    await settle()
    observations.clear()

    # A5-04-02 data telegram: 50 % humidity, 20 °C
    module.receive(ERP1Telegram(RORG.RORG_4BS, bytes([0x00, 125, 125, 0x0A]), SENSOR))
    await settle()

    decoded = {o.entity: o.values for o in observations if o.device == SENSOR}
    assert decoded["humidity"] == {Observable.HUMIDITY: 50.0}
    assert decoded["temperature"] == {Observable.TEMPERATURE: 20.0}


def sender_of(gateway: Gateway, address: EURID):
    return next(s for s, devices in gateway.sender_slots.items() if address in devices)


async def test_re_teach_in_keeps_the_sender(module, learning_gateway):
    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()
    sender = sender_of(learning_gateway, SENSOR)

    module.receive(teach_in_query(0x04, 0x02, Manufacturer.ELTAKO))
    await settle()

    assert learning_gateway.device_spec(SENSOR).device_type.eep == EEP("A5-04-02")
    assert sender_of(learning_gateway, SENSOR) == sender


async def test_re_teach_in_with_the_same_eep_is_confirmed_again(
    module, learning_gateway, taught_in
):
    """A bidirectional device that teaches in again (e.g. after a reset) waits for the response."""
    module.receive(teach_in_query(0x38, 0x08, Manufacturer.RESERVED))
    await settle()
    module.receive(teach_in_query(0x38, 0x08, Manufacturer.RESERVED))
    await settle()

    assert taught_in == [(SENSOR, EEP("A5-38-08"))]
    slot = BaseAddress(int(BASE_ID) + 1)
    assert [t.sender for t in module.sent_telegrams] == [slot, slot]
    assert all(t.bitstring_raw_value(26, 1) == 1 for t in module.sent_telegrams)


async def test_unsupported_eep_is_ignored(module, taught_in):
    module.receive(teach_in_query(0x3F, 0x7F, Manufacturer.THERMOKON))
    await settle()

    assert taught_in == []
    assert module.sent_telegrams == []


# --- UTE teach-in -------------------------------------------------------------------------

ACTUATOR = EURID("01:23:45:68")


def ute_teach_in_query(
    eep: EEP, request: int = 0, command: int = 0, sender: EURID = ACTUATOR
) -> ERP1Telegram:
    """A UTE teach-in query that expects a response, as a bidirectional device sends it.

    request: 0 teach-in, 1 teach-out, 2 teach-in or teach-out; command: 0 query, 1 response.
    """
    telegram = ERP1Telegram(RORG.RORG_UTE, bytes(7), sender)
    telegram.set_bitstring_raw_value(0, 1, 1)  # bidirectional communication
    telegram.set_bitstring_raw_value(1, 1, 0)  # teach-in response expected
    telegram.set_bitstring_raw_value(2, 2, request)
    telegram.set_bitstring_raw_value(4, 4, command)
    telegram.set_bitstring_raw_value(8, 8, 0xFF)  # all channels
    telegram.set_bitstring_raw_value(16, 8, Manufacturer.ELTAKO.id & 0xFF)
    telegram.set_bitstring_raw_value(24, 8, Manufacturer.ELTAKO.id >> 8)
    telegram.set_bitstring_raw_value(32, 8, eep.type)
    telegram.set_bitstring_raw_value(40, 8, eep.func)
    telegram.set_bitstring_raw_value(48, 8, eep.rorg)
    return telegram


def ute_responses(module: FakeESP3Module) -> list[int]:
    """Response types (bits 2...3) of the UTE responses the gateway sent."""
    return [
        t.bitstring_raw_value(2, 2)
        for t in module.sent_telegrams
        if t.rorg == RORG.RORG_UTE
    ]


NOT_ACCEPTED = 0
ACCEPTED = 1
DELETED = 2
EEP_NOT_SUPPORTED = 3


async def test_ute_teach_in_registers_the_device(module, learning_gateway, taught_in):
    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()

    assert taught_in == [(ACTUATOR, EEP("D2-01-12"))]
    assert learning_gateway.device_spec(ACTUATOR).device_type.eep == EEP("D2-01-12")
    assert ute_responses(module) == [ACCEPTED]


async def test_ute_re_teach_in_with_the_same_eep_changes_nothing(
    module, learning_gateway, taught_in
):
    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()
    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()

    assert taught_in == [(ACTUATOR, EEP("D2-01-12"))]
    assert ute_responses(module) == [ACCEPTED, ACCEPTED]


async def test_ute_re_teach_in_with_another_eep_is_reported(
    module, learning_gateway, taught_in
):
    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()
    sender = sender_of(learning_gateway, ACTUATOR)

    module.receive(ute_teach_in_query(EEP("D2-05-00")))
    await settle()

    assert taught_in == [(ACTUATOR, EEP("D2-01-12")), (ACTUATOR, EEP("D2-05-00"))]
    assert learning_gateway.device_spec(ACTUATOR).device_type.eep == EEP("D2-05-00")
    assert sender_of(learning_gateway, ACTUATOR) == sender
    assert ute_responses(module) == [ACCEPTED, ACCEPTED]


async def test_ute_re_teach_in_with_the_base_eep_keeps_the_registered_variant(
    module, learning_gateway, taught_in
):
    variant = EEP("A5-30-03.ELTAKO.FSM60B")
    learning_gateway.add_device(
        address=ACTUATOR, device_type=DeviceType.generic(variant)
    )

    module.receive(ute_teach_in_query(EEP("A5-30-03")))
    await settle()

    assert taught_in == []
    assert learning_gateway.device_spec(ACTUATOR).device_type.eep == variant


async def test_ute_teach_in_or_teach_out_teaches_in_an_unknown_device(
    module, learning_gateway, taught_in
):
    module.receive(ute_teach_in_query(EEP("D2-01-12"), request=2))
    await settle()

    assert taught_in == [(ACTUATOR, EEP("D2-01-12"))]
    assert ute_responses(module) == [ACCEPTED]


async def test_ute_teach_in_or_teach_out_teaches_out_a_registered_device(
    module, learning_gateway
):
    await learning_gateway.start_learning(timeout=5, allow_teach_out=True)
    learning_gateway.add_device(
        address=ACTUATOR, device_type=DeviceType.generic(EEP("D2-01-12"))
    )

    module.receive(ute_teach_in_query(EEP("D2-01-12"), request=2))
    await settle()

    assert learning_gateway.device_spec(ACTUATOR) is None
    assert ute_responses(module) == [DELETED]


@pytest.mark.parametrize("request_type", [1, 2])
async def test_ute_teach_out_is_refused_unless_the_session_allows_it(
    module, learning_gateway, request_type
):
    learning_gateway.add_device(
        address=ACTUATOR, device_type=DeviceType.generic(EEP("D2-01-12"))
    )

    module.receive(ute_teach_in_query(EEP("D2-01-12"), request=request_type))
    await settle()

    assert learning_gateway.device_spec(ACTUATOR) is not None
    assert ute_responses(module) == [NOT_ACCEPTED]


async def test_ute_teach_out_of_an_unknown_device_is_refused(module, learning_gateway):
    await learning_gateway.start_learning(timeout=5, allow_teach_out=True)

    module.receive(ute_teach_in_query(EEP("D2-01-12"), request=1))
    await settle()

    assert ute_responses(module) == [NOT_ACCEPTED]


async def test_ute_teach_in_with_an_unsupported_eep_is_refused(
    module, learning_gateway, taught_in
):
    module.receive(ute_teach_in_query(EEP("D2-3F-7F")))
    await settle()

    assert taught_in == []
    assert learning_gateway.device_spec(ACTUATOR) is None
    assert ute_responses(module) == [EEP_NOT_SUPPORTED]


async def test_ute_response_of_another_controller_is_not_a_teach_in(
    module, learning_gateway, taught_in
):
    module.receive(ute_teach_in_query(EEP("D2-01-12"), command=1))
    await settle()

    assert taught_in == []
    assert module.sent_telegrams == []


# --- 4BS teach-in: telegrams that are not taken -----------------------------------------


async def test_4bs_teach_in_of_another_device_than_the_one_learned_is_ignored(
    module, learning_gateway, taught_in
):
    await learning_gateway.start_learning(timeout=5, for_device=EURID("01:23:45:69"))

    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()

    assert taught_in == []
    assert module.sent_telegrams == []


async def test_4bs_teach_in_response_of_another_controller_is_not_a_teach_in(
    module, taught_in
):
    telegram = teach_in_query(0x02, 0x05, Manufacturer.ELTAKO)
    telegram.set_bitstring_raw_value(27, 1, 1)  # learn status: response
    module.receive(telegram)
    await settle()

    assert taught_in == []
    assert module.sent_telegrams == []


async def test_4bs_teach_in_without_eep_registers_nothing(
    module, learning_gateway, taught_in
):
    module.receive(ERP1Telegram(RORG.RORG_4BS, bytes(4), SENSOR))  # learn type 0
    await settle()

    assert taught_in == []
    assert learning_gateway.device_spec(SENSOR) is None
    assert module.sent_telegrams == []


# --- sender slots of taught-in devices ----------------------------------------------------

SENDER_ADDRESSED = [
    pytest.param(
        lambda: teach_in_query(0x38, 0x08, Manufacturer.RESERVED, sender=ACTUATOR),
        id="4bs",
    ),
    pytest.param(lambda: ute_teach_in_query(EEP("A5-38-08")), id="ute"),
]
"""Teach-in queries of a sender-addressed device (A5-38-08), which needs a slot of its own."""


@pytest.mark.parametrize("query", SENDER_ADDRESSED)
async def test_sender_addressed_device_gets_the_first_free_slot(
    module, learning_gateway, query
):
    learning_gateway.add_device(
        address=EURID("01:00:00:01"),
        device_type=DeviceType.generic(EEP("A5-38-08")),
        sender=BaseAddress(int(BASE_ID) + 1),
    )

    module.receive(query())
    await settle()

    assert sender_of(learning_gateway, ACTUATOR) == BaseAddress(int(BASE_ID) + 2)
    assert module.sent_telegrams[-1].sender == BaseAddress(int(BASE_ID) + 2)


@pytest.mark.parametrize("query", SENDER_ADDRESSED)
async def test_sender_addressed_device_gets_the_base_id_if_all_slots_are_taken(
    module, learning_gateway, query
):
    for offset in range(1, 128):
        learning_gateway.add_device(
            address=EURID(0x01000000 + offset),
            device_type=DeviceType.generic(EEP("A5-38-08")),
            sender=BaseAddress(int(BASE_ID) + offset),
        )

    module.receive(query())
    await settle()

    assert sender_of(learning_gateway, ACTUATOR) == BASE_ID


# --- learning mode ------------------------------------------------------------------------


async def test_learning_needs_the_base_id():
    with pytest.raises(RuntimeError):
        await Gateway("/dev/null").start_learning()


async def test_learning_refuses_a_sender_of_another_base_id(learning_gateway):
    with pytest.raises(ValueError):
        await learning_gateway.start_learning(sender=BaseAddress(int(BASE_ID) + 128))


async def test_learning_answers_with_the_chosen_sender(module, learning_gateway):
    chosen = BaseAddress(int(BASE_ID) + 5)
    await learning_gateway.start_learning(timeout=5, sender=chosen)

    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()

    assert module.sent_telegrams[-1].sender == chosen
    assert sender_of(learning_gateway, ACTUATOR) == chosen


async def test_learning_ends_after_the_timeout_of_the_last_start(
    module, learning_gateway
):
    """Restarting learning replaces the timeout; the remaining time counts down each second."""
    observations: list[Observation] = []
    learning_gateway.add_observation_callback(observations.append)

    def reported(entity: str) -> list:
        return [
            next(iter(o.values.values()))
            for o in observations
            if o.device == MODULE_EURID and o.entity == entity
        ]

    await learning_gateway.start_learning(timeout=1)
    await learning_gateway.start_learning(timeout=2)
    await asyncio.sleep(1.2)
    assert reported("learning_active") == [True, True]

    await asyncio.sleep(1.0)
    assert reported("learning_active") == [True, True, False]
    assert reported("learning_remaining")[:3] == [1, 2, 1]
    assert reported("learning_remaining")[-1] == 0

    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()
    assert learning_gateway.device_spec(SENSOR) is None


# --- teach-in responses the module refuses ------------------------------------------------


@pytest.fixture
def refusing(module: FakeESP3Module) -> FakeESP3Module:
    """The module refuses to send radio telegrams, e.g. at its duty cycle limit."""
    module.radio_response = ResponseCode.DUTY_CYCLE_LOCK
    return module


async def test_ute_teach_in_registers_nothing_if_the_response_is_not_sent(
    refusing, learning_gateway, taught_in, caplog
):
    """The device waits for the response: without it, it is not taught in either."""
    refusing.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()

    assert "Failed to send UTE response" in caplog.text
    assert learning_gateway.device_spec(ACTUATOR) is None
    assert taught_in == []


async def test_ute_re_teach_in_keeps_the_eep_if_the_response_is_not_sent(
    refusing, learning_gateway, taught_in
):
    learning_gateway.add_device(
        address=ACTUATOR, device_type=DeviceType.generic(EEP("D2-01-12"))
    )

    refusing.receive(ute_teach_in_query(EEP("D2-05-00")))
    await settle()

    assert learning_gateway.device_spec(ACTUATOR).device_type.eep == EEP("D2-01-12")
    assert taught_in == []


async def test_ute_teach_out_keeps_the_device_if_the_response_is_not_sent(
    refusing, learning_gateway
):
    await learning_gateway.start_learning(timeout=5, allow_teach_out=True)
    learning_gateway.add_device(
        address=ACTUATOR, device_type=DeviceType.generic(EEP("D2-01-12"))
    )

    refusing.receive(ute_teach_in_query(EEP("D2-01-12"), request=1))
    await settle()

    assert learning_gateway.device_spec(ACTUATOR) is not None


async def test_4bs_teach_in_registers_the_device_even_if_the_response_is_not_sent(
    refusing, learning_gateway, taught_in, caplog
):
    """A sensor sends the same query as a bidirectional device and never listens."""
    refusing.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()

    assert "Failed to send 4BS teach-in response" in caplog.text
    assert taught_in == [(SENSOR, EEP("A5-02-05"))]


# --- UTE teach-ins while a response is being sent -----------------------------------------


async def test_ute_teach_ins_at_the_same_time_get_different_slots(
    module, learning_gateway
):
    """A slot promised in a response that is not sent yet is not given to another device."""
    other = EURID("01:23:45:6A")
    module.receive(ute_teach_in_query(EEP("A5-38-08")))
    module.receive(ute_teach_in_query(EEP("A5-38-08"), sender=other))
    await settle()

    assert sender_of(learning_gateway, ACTUATOR) == BaseAddress(int(BASE_ID) + 1)
    assert sender_of(learning_gateway, other) == BaseAddress(int(BASE_ID) + 2)
    assert [t.sender for t in module.sent_telegrams] == [
        BaseAddress(int(BASE_ID) + 1),
        BaseAddress(int(BASE_ID) + 2),
    ]


async def test_ute_query_repeated_before_the_response_gets_the_same_sender(
    module, learning_gateway, taught_in
):
    module.receive(ute_teach_in_query(EEP("A5-38-08")))
    module.receive(ute_teach_in_query(EEP("A5-38-08")))
    await settle()

    assert taught_in == [(ACTUATOR, EEP("A5-38-08.ELTAKO"))]
    assert [t.sender for t in module.sent_telegrams] == [
        BaseAddress(int(BASE_ID) + 1),
        BaseAddress(int(BASE_ID) + 1),
    ]


async def test_ute_teach_in_uses_the_manufacturer_specific_eep_if_supported(
    module, learning_gateway, taught_in
):
    """As for 4BS: the query names the manufacturer (Eltako here), which selects its variant."""
    module.receive(ute_teach_in_query(EEP("A5-38-08")))
    await settle()

    assert taught_in == [(ACTUATOR, EEP("A5-38-08.ELTAKO"))]


# --- manufacturers that Manufacturer does not list ----------------------------------------

UNLISTED_MANUFACTURER_ID = 0x7F0


def unlisted_4bs_query() -> ERP1Telegram:
    telegram = teach_in_query(0x04, 0x02, Manufacturer.RESERVED)
    telegram.set_bitstring_raw_value(13, 11, UNLISTED_MANUFACTURER_ID)
    return telegram


def unlisted_ute_query() -> ERP1Telegram:
    telegram = ute_teach_in_query(EEP("D2-01-12"))
    telegram.set_bitstring_raw_value(16, 8, UNLISTED_MANUFACTURER_ID & 0xFF)
    telegram.set_bitstring_raw_value(24, 8, UNLISTED_MANUFACTURER_ID >> 8)
    return telegram


def manufacturer_id_of(response: ERP1Telegram) -> int:
    if response.rorg == RORG.RORG_UTE:
        return (
            response.bitstring_raw_value(29, 3) << 8
        ) | response.bitstring_raw_value(16, 8)
    return response.bitstring_raw_value(13, 11)


@pytest.mark.parametrize(
    ("query", "address", "eep"),
    [
        pytest.param(unlisted_4bs_query, SENSOR, EEP("A5-04-02"), id="4bs"),
        pytest.param(unlisted_ute_query, ACTUATOR, EEP("D2-01-12"), id="ute"),
    ],
)
async def test_teach_in_response_echoes_a_manufacturer_id_that_is_not_listed(
    module, learning_gateway, taught_in, query, address, eep
):
    """The response echoes the requesting device's manufacturer ID (EEP 2.6.8, UTE response)."""
    assert Manufacturer.from_id(UNLISTED_MANUFACTURER_ID) is None

    module.receive(query())
    await settle()

    assert taught_in == [(address, eep)]
    assert len(module.sent_telegrams) == 1
    assert manufacturer_id_of(module.sent_telegrams[0]) == UNLISTED_MANUFACTURER_ID


# --- the learning toggle (send_gateway_instruction) and the learning sender options -------------------


async def test_learning_toggle_stops_and_starts_learning(
    module, learning_gateway, taught_in
):
    """Started with the gateway's config: learning_timeout and learning_sender."""
    observations: list[Observation] = []
    learning_gateway.add_observation_callback(observations.append)
    learning_gateway.set_gateway_config("learning_timeout", "60")

    await learning_gateway.send_gateway_instruction(
        LearningToggle()
    )  # the fixture's session: stop
    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()
    assert taught_in == []

    await learning_gateway.send_gateway_instruction(LearningToggle())  # start
    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()
    assert taught_in == [(SENSOR, EEP("A5-02-05"))]
    remaining = [
        o.values[Observable.LEARNING_REMAINING]
        for o in observations
        if o.entity == "learning_remaining"
    ]
    assert remaining[-1] == 60


@pytest.mark.parametrize(
    ("config", "sender"),
    [
        ("5", BaseAddress(int(BASE_ID) + 5)),
        ("eurid", MODULE_EURID),
    ],
)
async def test_learning_toggle_answers_from_the_configured_sender(
    module, learning_gateway, config, sender
):
    learning_gateway.stop_learning()
    learning_gateway.set_gateway_config("learning_sender", config)
    await learning_gateway.send_gateway_instruction(LearningToggle())

    module.receive(ute_teach_in_query(EEP("D2-01-12")))
    await settle()

    assert module.sent_telegrams[-1].sender == sender
    assert sender_of(learning_gateway, ACTUATOR) == sender


async def test_learning_toggle_for_one_device_ignores_the_others(
    module, learning_gateway, taught_in
):
    learning_gateway.stop_learning()
    await learning_gateway.send_gateway_instruction(
        LearningToggle(for_device=EURID("01:23:45:69"))
    )

    module.receive(teach_in_query(0x02, 0x05, Manufacturer.ELTAKO))
    await settle()

    assert taught_in == []


async def test_gateway_instruction_other_than_the_learning_toggle_is_refused(
    learning_gateway,
):
    with pytest.raises(ValueError):
        await learning_gateway.send_gateway_instruction(CentralDimOff())


async def test_learning_toggle_before_start_raises(module):
    with pytest.raises(RuntimeError):
        await Gateway("/dev/null").send_gateway_instruction(LearningToggle())


def test_learning_sender_options_before_start_offer_auto_only():
    (option,) = Gateway("/dev/null").learning_sender_options()

    assert option == ("auto", None, [])
    assert (option.value, option.address, option.devices) == option


async def test_learning_sender_options_name_the_devices_on_a_slot(learning_gateway):
    dimmer = EURID("01:00:00:01")
    learning_gateway.add_device(
        dimmer,
        DeviceType.generic(EEP("A5-38-08")),
        sender=BaseAddress(int(BASE_ID) + 3),
    )

    options = {
        value: devices
        for value, _, devices in learning_gateway.learning_sender_options()
    }

    assert options["3"] == [dimmer]
    assert options["4"] == []


async def test_learning_sender_options_for_a_device_leave_out_taken_slots(
    learning_gateway,
):
    """For a sender-addressed device: its own slot and the free ones, but not slot 0."""
    dimmer, other = EURID("01:00:00:01"), EURID("01:00:00:02")
    for device, offset in ((dimmer, 3), (other, 4)):
        learning_gateway.add_device(
            device,
            DeviceType.generic(EEP("A5-38-08")),
            sender=BaseAddress(int(BASE_ID) + offset),
        )

    values = [value for value, _, _ in learning_gateway.learning_sender_options(dimmer)]

    assert "3" in values
    assert "4" not in values
    assert "0" not in values
    assert "5" in values
