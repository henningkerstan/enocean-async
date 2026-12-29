"""Tests for Gateway.teach_in(): the learn telegram, and the answer of the device."""

import asyncio

from fake_esp3 import BASE_ID, FakeESP3Module, settle
import pytest

from enocean_async import EURID, BaseAddress, Gateway, GatewayTeachInResult
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.esp3.response import ResponseCode

ACTUATOR = EURID("01:02:03:04")
SLOT = BaseAddress(int(BASE_ID) + 5)  # FF:80:12:85
ACKNOWLEDGEMENT = "80128508"  # the lower 24 bits of SLOT, then 0x08


def from_actuator(rorg: RORG, data: str) -> ERP1Telegram:
    return ERP1Telegram(rorg, bytes.fromhex(data), ACTUATOR)


async def teach_in_answered_with(
    gateway: Gateway,
    module: FakeESP3Module,
    *answers: ERP1Telegram,
    timeout: float = 1.0,
) -> GatewayTeachInResult:
    """teach_in() of ACTUATOR; *answers* arrive once the learn telegram is sent."""
    task = asyncio.create_task(gateway.teach_in(ACTUATOR, timeout=timeout))
    await settle()
    for telegram in answers:
        module.receive(telegram)
    return await task


@pytest.mark.parametrize(
    ("device_type_id", "acknowledges"),
    [
        ("ELTAKO/FSR61", True),
        ("ELTAKO/FUD61NPN", True),
        # whether they acknowledge is not known
        ("ELTAKO/FSB61NP", False),
        ("ELTAKO/FSUD", False),
    ],
)
def test_eltako_actuators_that_acknowledge_a_teach_in(
    device_type_id: str, acknowledges: bool
):
    eep = DEVICE_TYPES[device_type_id].eep
    assert EEP_SPECIFICATIONS[eep].acknowledges_teach_in is acknowledges


@pytest.mark.parametrize(
    ("device_type_id", "learn_telegram"),
    [
        ("ELTAKO/FSR61", "E0400D80"),
        ("ELTAKO/FUD61NPN", "E0400D80"),
    ],
)
@pytest.mark.parametrize(
    ("rorg", "data", "expected"),
    [
        pytest.param(
            RORG.RORG_4BS,
            ACKNOWLEDGEMENT,
            GatewayTeachInResult.ACKNOWLEDGED,
            id="acknowledged",
        ),
        pytest.param(
            RORG.RORG_MSC,
            "00D0FE030400",
            GatewayTeachInResult.ACKNOWLEDGED,
            id="id_learned",
        ),
        pytest.param(
            RORG.RORG_MSC,
            "00D0FEFC0100",
            GatewayTeachInResult.REJECTED,
            id="not_accepted",
        ),
    ],
)
async def test_teach_in_gets_the_answer_of_the_device(
    gateway: Gateway,
    module: FakeESP3Module,
    device_type_id: str,
    learn_telegram: str,
    rorg: RORG,
    data: str,
    expected: GatewayTeachInResult,
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES[device_type_id], sender=SLOT)

    result = await teach_in_answered_with(gateway, module, from_actuator(rorg, data))

    assert result is expected
    sent = module.sent_telegrams[-1]
    assert (sent.sender, sent.telegram_data.hex().upper()) == (SLOT, learn_telegram)


async def test_learn_mode_status_is_no_answer(gateway: Gateway, module: FakeESP3Module):
    """Captured from an Eltako FSSG-230V: learn mode started and open come before the answer."""
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)

    result = await teach_in_answered_with(
        gateway,
        module,
        from_actuator(RORG.RORG_MSC, "00D0FF00000410"),
        from_actuator(RORG.RORG_MSC, "00D0FE0303010076"),
        timeout=0.05,
    )

    assert result is GatewayTeachInResult.NO_ANSWER


async def test_without_an_answer_in_time(gateway: Gateway, module: FakeESP3Module):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)

    result = await teach_in_answered_with(gateway, module, timeout=0.01)

    assert result is GatewayTeachInResult.NO_ANSWER
    assert len(module.sent_telegrams) == 1


async def test_an_acknowledgement_of_another_sender_is_no_answer(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)

    result = await teach_in_answered_with(
        gateway, module, from_actuator(RORG.RORG_4BS, "80128608"), timeout=0.05
    )

    assert result is GatewayTeachInResult.NO_ANSWER


async def test_an_acknowledgement_from_another_device_is_no_answer(
    gateway: Gateway, module: FakeESP3Module
):
    other = EURID("01:02:03:05")
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    gateway.add_device(other, DEVICE_TYPES["ELTAKO/FSR61"])

    result = await teach_in_answered_with(
        gateway,
        module,
        ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(ACKNOWLEDGEMENT), other),
        timeout=0.05,
    )

    assert result is GatewayTeachInResult.NO_ANSWER


async def test_the_slot_assigned_by_the_teach_in_is_acknowledged(
    gateway: Gateway, module: FakeESP3Module
):
    """Added without a sender, the device gets its slot with the learn telegram."""
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"])
    task = asyncio.create_task(gateway.teach_in(ACTUATOR, timeout=1.0))
    await settle()
    slot = module.sent_telegrams[-1].sender

    module.receive(from_actuator(RORG.RORG_4BS, f"{int(slot) & 0xFFFFFF:06X}08"))

    assert await task is GatewayTeachInResult.ACKNOWLEDGED
    assert slot != BASE_ID


async def test_a_sender_given_to_teach_in_is_acknowledged(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    given = BaseAddress(int(BASE_ID) + 6)
    task = asyncio.create_task(gateway.teach_in(ACTUATOR, sender=given, timeout=1.0))
    await settle()

    module.receive(from_actuator(RORG.RORG_4BS, ACKNOWLEDGEMENT))  # SLOT, not given
    module.receive(from_actuator(RORG.RORG_4BS, "80128608"))

    assert await task is GatewayTeachInResult.ACKNOWLEDGED
    assert module.sent_telegrams[-1].sender == given


@pytest.mark.parametrize(
    ("device_type_id", "learn_telegram"),
    [
        ("ELTAKO/FSUD", "02000000"),
        ("ELTAKO/FSB61NP", "FFF80D80"),
    ],
)
async def test_a_profile_without_an_answer_is_sent_only(
    gateway: Gateway,
    module: FakeESP3Module,
    device_type_id: str,
    learn_telegram: str,
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES[device_type_id], sender=SLOT)

    result = await gateway.teach_in(ACTUATOR)

    assert result is GatewayTeachInResult.SENT
    sent = module.sent_telegrams[-1]
    assert (sent.sender, sent.telegram_data.hex().upper()) == (SLOT, learn_telegram)


@pytest.mark.parametrize("device_type_id", ["ELTAKO/FSR61", "ELTAKO/FSUD"])
async def test_a_learn_telegram_the_module_refuses_is_not_sent(
    gateway: Gateway, module: FakeESP3Module, device_type_id: str
):
    module.radio_response = ResponseCode.ERROR
    gateway.add_device(ACTUATOR, DEVICE_TYPES[device_type_id], sender=SLOT)

    # at once, not after the timeout
    result = await asyncio.wait_for(gateway.teach_in(ACTUATOR, timeout=10.0), 1.0)

    assert result is GatewayTeachInResult.NOT_SENT


async def test_an_answer_before_the_module_responds_is_not_missed(
    gateway: Gateway, module: FakeESP3Module
):
    """The device may answer before the module has responded to the learn telegram."""
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    gateway.add_esp3_sent_callback(
        lambda packet: module.receive(from_actuator(RORG.RORG_4BS, ACKNOWLEDGEMENT))
    )

    result = await gateway.teach_in(ACTUATOR, timeout=0.05)

    assert result is GatewayTeachInResult.ACKNOWLEDGED


async def test_a_device_can_be_taught_in_again(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    answer = from_actuator(RORG.RORG_4BS, ACKNOWLEDGEMENT)

    first = await teach_in_answered_with(gateway, module, answer)
    second = await teach_in_answered_with(gateway, module, answer)

    assert (first, second) == (
        GatewayTeachInResult.ACKNOWLEDGED,
        GatewayTeachInResult.ACKNOWLEDGED,
    )
    assert len(module.sent_telegrams) == 2


async def test_a_cancelled_teach_in_waits_no_more(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    cancelled = asyncio.create_task(gateway.teach_in(ACTUATOR, timeout=10.0))
    await settle()

    cancelled.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cancelled

    result = await teach_in_answered_with(
        gateway, module, from_actuator(RORG.RORG_4BS, ACKNOWLEDGEMENT)
    )
    assert result is GatewayTeachInResult.ACKNOWLEDGED


async def test_a_teach_in_that_cannot_be_sent_waits_no_more(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    module.unplug()

    # not connected: refused as by send_instruction(), and again, not as a teach-in still waiting
    for _ in range(2):
        with pytest.raises(ConnectionError):
            await gateway.teach_in(ACTUATOR)


async def test_a_device_changing_its_eep_ends_the_wait(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    await gateway.start_learning(timeout=5)
    task = asyncio.create_task(gateway.teach_in(ACTUATOR, timeout=10.0))
    await settle()

    # a 4BS teach-in of A5-02-05 (Eltako) from the same address: registered anew
    module.receive(from_actuator(RORG.RORG_4BS, "08280D80"))
    await settle()
    module.receive(from_actuator(RORG.RORG_4BS, ACKNOWLEDGEMENT))

    assert await asyncio.wait_for(task, 1.0) is GatewayTeachInResult.NO_ANSWER


async def test_a_second_teach_in_while_waiting_is_refused(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    first = asyncio.create_task(gateway.teach_in(ACTUATOR, timeout=1.0))
    await settle()

    with pytest.raises(RuntimeError):
        await gateway.teach_in(ACTUATOR)

    module.receive(from_actuator(RORG.RORG_4BS, ACKNOWLEDGEMENT))
    assert await first is GatewayTeachInResult.ACKNOWLEDGED
    assert len(module.sent_telegrams) == 1


async def test_removing_the_device_ends_the_wait(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    task = asyncio.create_task(gateway.teach_in(ACTUATOR, timeout=10.0))
    await settle()

    gateway.remove_device(ACTUATOR)

    assert await asyncio.wait_for(task, 1.0) is GatewayTeachInResult.NO_ANSWER


async def test_stopping_the_gateway_ends_the_wait(
    gateway: Gateway, module: FakeESP3Module
):
    gateway.add_device(ACTUATOR, DEVICE_TYPES["ELTAKO/FSR61"], sender=SLOT)
    task = asyncio.create_task(gateway.teach_in(ACTUATOR, timeout=10.0))
    await settle()

    await gateway.stop()

    assert await asyncio.wait_for(task, 1.0) is GatewayTeachInResult.NO_ANSWER


async def test_an_unknown_device_is_refused(gateway: Gateway):
    with pytest.raises(ValueError):
        await gateway.teach_in(ACTUATOR)
