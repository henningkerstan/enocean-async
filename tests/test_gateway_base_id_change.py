"""Changing the module's base ID (CO_WR_IDBASE), module simulated on the serial level."""

from fake_esp3 import BASE_ID, MODULE_EURID, FakeESP3Module, install
import pytest

from enocean_async import EEP, EURID, BaseAddress, DeviceType, Gateway, LearnTelegram
from enocean_async.gateway import BaseIDChangeError
from enocean_async.protocol.esp3.common_command import CommonCommandCode
from enocean_async.protocol.esp3.response import ResponseCode

NEW_BASE_ID = BaseAddress("FF:90:00:00")
SAFETY_FLAG = 0x7B


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    yield gateway
    await gateway.stop()


async def test_base_id_is_changed(module, gateway):
    assert await gateway.change_base_id(NEW_BASE_ID, SAFETY_FLAG) == NEW_BASE_ID

    assert module.base_id == NEW_BASE_ID
    assert gateway.base_id == NEW_BASE_ID


async def test_change_without_the_safety_flag_is_refused(module, gateway):
    with pytest.raises(ValueError):
        await gateway.change_base_id(NEW_BASE_ID)

    assert module.base_id == BASE_ID


async def test_change_to_the_current_base_id_is_refused(module, gateway):
    with pytest.raises(ValueError):
        await gateway.change_base_id(BASE_ID, SAFETY_FLAG)


async def test_change_needs_a_connection(module):
    gateway = Gateway("/dev/null")

    with pytest.raises(ConnectionError):
        await gateway.change_base_id(NEW_BASE_ID, SAFETY_FLAG)


@pytest.mark.parametrize(
    ("return_code", "message"),
    [
        (ResponseCode.NOT_SUPPORTED, "not supported"),
        (ResponseCode.BASEID_OUT_OF_RANGE, "out of allowed range"),
        (ResponseCode.BASEID_MAX_REACHED, "maximum number"),
        (ResponseCode.ERROR, "ERROR"),
    ],
)
async def test_change_refused_by_the_module_raises(
    module, gateway, return_code, message
):
    module.base_id_write_response = return_code

    with pytest.raises(BaseIDChangeError, match=message):
        await gateway.change_base_id(NEW_BASE_ID, SAFETY_FLAG)

    assert gateway.base_id == BASE_ID


async def test_change_the_module_does_not_take_raises(module, gateway):
    """The module answers OK but keeps its base ID: reading it back shows it."""
    module.base_id_writable = False

    with pytest.raises(BaseIDChangeError, match="still the same"):
        await gateway.change_base_id(NEW_BASE_ID, SAFETY_FLAG)

    assert gateway.base_id == BASE_ID


async def test_change_without_an_answer_is_checked_by_reading_the_base_id(
    module, gateway
):
    """A module that takes the new base ID but does not answer: reading it back confirms it."""
    module.unanswered_commands.add(CommonCommandCode.CO_WR_IDBASE)

    def take_the_base_id(data: bytes, write=module.write) -> None:
        if data[6] == CommonCommandCode.CO_WR_IDBASE:
            module.base_id = BaseAddress(data[7:11])
        write(data)

    module.write = take_the_base_id

    assert await gateway.change_base_id(NEW_BASE_ID, SAFETY_FLAG) == NEW_BASE_ID
    assert gateway.base_id == NEW_BASE_ID


# --- the devices' senders ---------------------------------------------------------------------

DIMMER = EURID("01:00:00:01")
SWITCH = EURID("01:00:00:02")
OTHER = EURID("01:00:00:03")


def slot(base_id: BaseAddress, offset: int) -> BaseAddress:
    return BaseAddress(int(base_id) + offset)


def sender_of(gateway: Gateway, address: EURID):
    return next(
        (s for s, devices in gateway.sender_slots.items() if address in devices), None
    )


@pytest.fixture
def devices(gateway: Gateway) -> Gateway:
    """A dimmer on slot 3, a switch on the base ID, a device sending from the EURID."""
    gateway.add_device(
        DIMMER, DeviceType.generic(EEP("A5-38-08.ELTAKO")), sender=slot(BASE_ID, 3)
    )
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-12")), sender=BASE_ID)
    gateway.add_device(OTHER, DeviceType.generic(EEP("D2-01-12")), sender=MODULE_EURID)
    return gateway


async def test_senders_move_to_the_same_slots_of_the_new_base_id(devices, caplog):
    await devices.change_base_id(NEW_BASE_ID, SAFETY_FLAG)

    assert sender_of(devices, DIMMER) == slot(NEW_BASE_ID, 3)
    assert sender_of(devices, SWITCH) == NEW_BASE_ID
    assert sender_of(devices, OTHER) == MODULE_EURID
    assert "teach them in again" in caplog.text
    assert str(DIMMER) in caplog.text and str(SWITCH) in caplog.text
    assert str(OTHER) not in caplog.text


async def test_learn_telegram_after_a_change_is_sent_from_the_new_slot(module, devices):
    await devices.change_base_id(NEW_BASE_ID, SAFETY_FLAG)

    await devices.send_command(DIMMER, LearnTelegram())

    assert module.sent_telegrams[-1].sender == slot(NEW_BASE_ID, 3)


async def test_senders_stay_if_the_change_is_refused(module, devices):
    module.base_id_write_response = ResponseCode.BASEID_MAX_REACHED

    with pytest.raises(BaseIDChangeError):
        await devices.change_base_id(NEW_BASE_ID, SAFETY_FLAG)

    assert sender_of(devices, DIMMER) == slot(BASE_ID, 3)


async def test_slot_127_has_no_counterpart_under_the_highest_base_id(module, gateway):
    """FF:FF:FF:80 has slots 0 to 126 only: the device loses its slot and gets a free one."""
    highest = BaseAddress("FF:FF:FF:80")
    gateway.add_device(
        DIMMER, DeviceType.generic(EEP("A5-38-08.ELTAKO")), sender=slot(BASE_ID, 127)
    )

    await gateway.change_base_id(highest, SAFETY_FLAG)
    await gateway.send_command(DIMMER, LearnTelegram())

    assert module.sent_telegrams[-1].sender == slot(highest, 1)
    assert sender_of(gateway, DIMMER) == slot(highest, 1)
