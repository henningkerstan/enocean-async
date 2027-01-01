"""A shutter controlled through the gateway: its instructions, its answers and its state.

The positions and times are those of a NodOn SIN-2-RS-01, which answers an instruction at once with
the position it is at, and sends its position every 10 % of the way.
"""

import asyncio

from fake_esp3 import FakeESP3Module, settle
import pytest

from enocean_async import EEP, EURID, DeviceType, Gateway
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.protocol.esp3.response import ResponseCode
from enocean_async.semantics.instructions.cover import (
    CoverClose,
    CoverOpen,
    CoverSetPositionAndAngle,
    CoverStop,
)
from enocean_async.semantics.observable import Observable

SHUTTER = EURID("01:23:45:67")


class Shutter:
    """The shutter, and the states the gateway reports for it."""

    def __init__(self, gateway: Gateway, module: FakeESP3Module) -> None:
        self.module = module
        self.states: list[tuple[int | None, str | None]] = []
        gateway.add_device(SHUTTER, DeviceType.generic(EEP("D2-05-00")))
        gateway.add_observation_callback(self._observe)

    def _observe(self, observation) -> None:
        if observation.device == SHUTTER and observation.entity == "cover":
            self.states.append(
                (
                    observation.values.get(Observable.POSITION),
                    observation.values.get(Observable.COVER_STATE),
                )
            )

    async def report(self, position: int) -> None:
        """Send a position, in percent open (on the wire, 0 is open)."""
        self.module.receive(
            ERP1Telegram(
                rorg=RORG.RORG_VLD,
                telegram_data=bytes([100 - position, 0, 0, 4]),
                sender=SHUTTER,
            )
        )
        await settle()


@pytest.fixture
def shutter(gateway, module) -> Shutter:
    return Shutter(gateway, module)


async def test_close_and_stop_at_once(gateway, shutter):
    await shutter.report(74)
    await gateway.send_instruction(SHUTTER, CoverClose())
    await shutter.report(74)
    await gateway.send_instruction(SHUTTER, CoverStop())
    await shutter.report(71)
    assert shutter.states == [(74, None), (74, "closing"), (71, "stopped")]


async def test_set_position(gateway, shutter):
    await shutter.report(0)
    await gateway.send_instruction(SHUTTER, CoverSetPositionAndAngle(position=20))
    for position in (0, 10, 20):
        await shutter.report(position)
    assert shutter.states == [
        (0, "closed"),
        (0, "opening"),
        (10, "opening"),
        (20, "stopped"),
    ]


async def test_answer_before_the_module_confirms(gateway, module, shutter):
    await shutter.report(50)
    module.radio_response_delay = 0.05
    sending = asyncio.create_task(gateway.send_instruction(SHUTTER, CoverOpen()))
    await settle()
    await shutter.report(50)
    assert not sending.done()
    assert shutter.states[-1] == (50, "opening")
    await sending


async def test_command_the_module_refuses(gateway, module, shutter):
    await shutter.report(50)
    module.radio_response = ResponseCode.ERROR
    assert (await gateway.send_instruction(SHUTTER, CoverOpen())).refused
    await shutter.report(50)
    assert shutter.states[-1] == (50, "stopped")


async def test_command_that_is_cancelled(gateway, module, shutter):
    """Its waiting for the module ends, e.g. as Home Assistant stops."""
    await shutter.report(50)
    module.radio_response_delay = 0.05
    sending = asyncio.create_task(gateway.send_instruction(SHUTTER, CoverOpen()))
    await settle()
    sending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await sending
    await shutter.report(50)
    assert shutter.states[-1] == (50, "stopped")


async def test_up_first_as_configured(gateway, module, shutter):
    """A shutter sent down from 50 to 20 % goes up before, which must not be taken for closing."""
    gateway.set_device_config(SHUTTER, "repositioning_mode", "up_first")
    await shutter.report(50)
    await gateway.send_instruction(SHUTTER, CoverSetPositionAndAngle(position=20))
    for position in (50, 75, 100, 60, 20, 20):
        await shutter.report(position)
    assert shutter.states == [
        (50, None),
        (50, "stopped"),
        (75, "opening"),
        (100, "open"),
        (60, "closing"),
        (20, "closing"),
        (20, "stopped"),
    ]
