"""Received telegrams at the Gateway (module simulated on the serial level)."""

from fake_esp3 import MODULE_EURID, FakeESP3Module, settle

from enocean_async import EEP, EURID, DeviceType, Gateway, Observable, Observation
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SWITCH = EURID("01:23:45:67")


# D2-01 CMD 4 "Actuator status response": channel 0, output value 100 %
SWITCH_ON = bytes.fromhex("040064")


async def test_telegram_addressed_to_the_gateway_is_decoded(
    gateway: Gateway, module: FakeESP3Module
):
    """An actuator may address its status to the gateway instead of broadcasting it."""
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-01")))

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
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-01")))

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


# --- observations only of the device's entities -----------------------------------------


async def switch_observations(
    gateway: Gateway, module: FakeESP3Module, eep: str, channel: int
) -> tuple[set[str], list[Observation]]:
    """The entities of the observations of a D2-01 status (CMD 4) for an I/O channel, and all
    observations."""
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    gateway.add_device(SWITCH, DeviceType.generic(EEP(eep)))

    module.receive(ERP1Telegram(RORG.RORG_VLD, bytes([0x04, channel, 0x64]), SWITCH))
    await settle()

    return {o.entity for o in observations if o.device == SWITCH}, observations


async def test_status_of_the_channel_of_the_device_is_observed(gateway, module):
    entities, _ = await switch_observations(gateway, module, "D2-01-12", 1)

    assert "ch2_switch_state" in entities


async def test_status_without_a_channel_is_observed_on_the_first(gateway, module):
    # I/O 0x1E: not applicable, e.g. of a device with one channel
    entities, _ = await switch_observations(gateway, module, "D2-01-01", 0x1E)

    assert "ch1_switch_state" in entities


async def test_status_of_a_channel_the_device_does_not_have_is_dropped(gateway, module):
    """A status of channel 10 of a device with one: no observation of an entity ch10_…, which
    the device does not have; its telegram still counts for the metadata."""
    entities, _ = await switch_observations(gateway, module, "D2-01-01", 9)

    assert entities == {"rssi", "last_seen", "telegram_count"}


async def test_status_of_the_input_channel_is_dropped(gateway, module):
    # I/O 0x1F: the input channel, which no entity of D2-01 stands for
    entities, _ = await switch_observations(gateway, module, "D2-01-12", 0x1F)

    assert entities == {"rssi", "last_seen", "telegram_count"}


async def test_observations_are_only_of_entities_of_the_device_spec(gateway, module):
    """Whatever the I/O field of a status says, every observation is of an entity of the
    device."""
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-12")))

    for channel in range(32):
        module.receive(
            ERP1Telegram(RORG.RORG_VLD, bytes([0x04, channel, 0x64]), SWITCH)
        )
        await settle()

    spec = {entity.id for entity in gateway.device_spec(SWITCH).entities}
    assert {o.entity for o in observations if o.device == SWITCH} <= spec


async def test_status_of_a_dimmer_is_observed_on_its_light(gateway, module):
    """A dimming D2-01 type: the output value of its channel, on the light (0 = off)."""
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-16")))

    # channel 2 at 40 %
    module.receive(ERP1Telegram(RORG.RORG_VLD, bytes([0x04, 0x01, 0x28]), SWITCH))
    await settle()

    assert [
        (o.entity, o.values)
        for o in observations
        if o.device == SWITCH and o.entity.endswith("_light")
    ] == [
        (
            "ch2_light",
            {Observable.OUTPUT_VALUE: 40, Observable.SWITCH_STATE: True},
        )
    ]


async def test_dimmer_that_is_off_reports_its_light_off(gateway, module):
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    gateway.add_device(SWITCH, DeviceType.generic(EEP("D2-01-00")))

    module.receive(ERP1Telegram(RORG.RORG_VLD, bytes([0x04, 0x00, 0x00]), SWITCH))
    await settle()

    lights = [o.values for o in observations if o.entity == "ch1_light"]
    assert lights == [{Observable.OUTPUT_VALUE: 0, Observable.SWITCH_STATE: False}]
