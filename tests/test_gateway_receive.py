"""Received telegrams at the Gateway (module simulated on the serial level)."""

from fake_esp3 import MODULE_EURID, FakeESP3Module, install, settle
import pytest

from enocean_async import EEP, EURID, DeviceType, Gateway, Observable, Observation
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    yield gateway
    await gateway.stop()


SWITCH = EURID("01:23:45:67")


# D2-01 CMD 4 "Actuator status response": channel 0, output value 100 %
SWITCH_ON = bytes.fromhex("040064")


async def test_telegram_addressed_to_the_gateway_is_decoded(
    gateway: Gateway, module: FakeESP3Module
):
    """An actuator may address its status to the gateway instead of broadcasting it."""
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-00")))

    module.receive(
        ERP1Telegram(RORG.RORG_VLD, SWITCH_ON, SWITCH, destination=MODULE_EURID)
    )
    await settle()

    switch_states = [
        o.values[Observable.SWITCH_STATE]
        for o in observations
        if o.device == SWITCH and Observable.SWITCH_STATE in o.values
    ]
    assert switch_states == [True]


async def test_signal_strength_is_reported_in_negative_dbm(
    gateway: Gateway, module: FakeESP3Module
):
    """ESP3 carries the signal strength without its minus sign: 0x2D is -45 dBm."""
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-00")))

    module.receive(ERP1Telegram(RORG.RORG_VLD, SWITCH_ON, SWITCH, rssi=0x2D))
    await settle()

    rssi = [
        o.values[Observable.RSSI]
        for o in observations
        if o.device == SWITCH and Observable.RSSI in o.values
    ]
    assert rssi == [-45]


# D2-01 CMD 1 "Actuator set output": channel 0, output value 100 %
SET_SWITCH_ON = bytes.fromhex("010064")
OTHER_CONTROLLER = EURID("0A:0B:0C:0D")


async def test_command_of_another_controller_to_a_device_is_not_decoded(
    gateway: Gateway, module: FakeESP3Module
):
    """It is what the controller asks for, not what the device reports; the raw telegram is still passed on."""
    telegrams: list[ERP1Telegram] = []
    messages: list = []
    failures: list[str] = []
    gateway.add_erp1_received_callback(telegrams.append)
    gateway.add_eep_message_received_callback(messages.append)
    gateway.add_parsing_failed_callback(failures.append)
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-12")))

    module.receive(
        ERP1Telegram(RORG.RORG_VLD, SET_SWITCH_ON, OTHER_CONTROLLER, destination=SWITCH)
    )
    await settle()

    assert [t.sender for t in telegrams] == [OTHER_CONTROLLER]
    assert messages == []
    assert failures == [
        "Failed to decode ERP1 telegram to EEP message: sender 0A:0B:0C:0D is unknown."
    ]
