"""Commands sent through the gateway, byte by byte (module simulated on the serial level).

The expected bytes come from the specifications, not from the encoders: EEP 2.6.8 for
A5-38-08 and D2-05, and Eltako's telegram descriptions for
the Eltako variants.
"""

from fake_esp3 import FakeESP3Module
import pytest

from enocean_async import EEP, EURID, DeviceType, Gateway
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.semantics.action import Action
from enocean_async.semantics.entity import EntityType
from enocean_async.semantics.instruction import Instruction
from enocean_async.semantics.instructions.actuator import (
    ActuatorDimMode,
    QueryActuatorMeasurement,
    QueryActuatorStatus,
    SetActuatorOutput,
)
from enocean_async.semantics.instructions.central_command import (
    CentralDim,
    CentralDimOff,
    CentralSwitch,
)
from enocean_async.semantics.instructions.cover import (
    CloseCover,
    OpenCover,
    QueryCoverPositionAndAngle,
    SetCoverParameters,
    SetCoverPositionAndAngle,
    StopCover,
)
from enocean_async.semantics.instructions.fan import SetFanSpeed

DEVICE = EURID("01:23:45:67")


async def sent(
    gateway: Gateway,
    module: FakeESP3Module,
    eep: str,
    instruction: Instruction,
    config: dict | None = None,
) -> str:
    """The data bytes of the telegram the gateway sends for a instruction, as hex."""
    gateway.add_device(DEVICE, DeviceType.generic(EEP(eep)), config=config)
    await gateway.send_instruction(DEVICE, instruction)
    return module.sent_telegrams[-1].telegram_data.hex(" ")


# --- A5-38-08 central command: switching (command 1) ---------------------------------------
# DB3 command, DB2..DB1 time in 0.1 s, DB0: LRN (bit 3, 1 = data), LCK (bit 2), DEL (bit 1), SW (bit 0)


@pytest.mark.parametrize(
    ("instruction", "expected"),
    [
        (CentralSwitch(switch_on=True), "01 00 00 09"),
        (CentralSwitch(switch_on=False), "01 00 00 08"),
        (
            CentralSwitch(switch_on=False, time=5, lock=True, delay=True),
            "01 00 32 0e",
        ),
        (CentralSwitch(switch_on=True, time=0.3), "01 00 03 09"),
        (CentralSwitch(switch_on=True, time=6553.5), "01 ff ff 09"),
    ],
)
async def test_a5_38_08_switching(gateway, module, instruction, expected):
    assert await sent(gateway, module, "A5-38-08", instruction) == expected


# --- A5-38-08 central command: dimming (command 2) -----------------------------------------
# DB3 command, DB2 dimming value, DB1 ramping time in s,
# DB0: LRN (bit 3), EDIMR (bit 2, 1 = relative 0...100), STR (bit 1), SW (bit 0)


@pytest.mark.parametrize(
    ("instruction", "config", "expected"),
    [
        pytest.param(CentralDim(dim_value=50), None, "02 32 00 0d", id="relative"),
        pytest.param(
            CentralDim(dim_value=50, use_relative=False),
            None,
            "02 80 00 09",
            id="absolute",
        ),
        pytest.param(
            CentralDim(dim_value=50),
            {"dimming_range": "absolute"},
            "02 80 00 09",
            id="absolute_by_config",
        ),
        pytest.param(
            CentralDim(dim_value=100),
            {"min_brightness": 20.0, "max_brightness": 80.0},
            "02 50 00 0d",
            id="scaled_to_max_brightness",
        ),
        pytest.param(
            CentralDim(dim_value=50, ramp_time=5, store=True),
            None,
            "02 32 05 0f",
            id="ramp_and_store",
        ),
        pytest.param(
            CentralDim(dim_value=50, switch_on=False), None, "02 32 00 0c", id="off"
        ),
    ],
)
async def test_a5_38_08_dimming(gateway, module, instruction, config, expected):
    assert await sent(gateway, module, "A5-38-08", instruction, config) == expected


# --- A5-38-08 central command: blinds (command 7) ------------------------------------------
# DB3 command, DB2 P1, DB1 P2, DB0: FUNC (bits 7...4), LRN (bit 3),
# SSF (bit 2, 0 = send new status), PAF (bit 1, 1 = position and angle given), SMF (bit 0)


@pytest.mark.parametrize(
    ("instruction", "expected"),
    [
        (StopCover(), "07 00 00 18"),
        (OpenCover(), "07 00 00 28"),
        (CloseCover(), "07 00 00 38"),
        # position 60 % open = 40 % (0x28) on the wire, where 0 = open; angle 50 % of 90° = 45°
        # = 22 steps of 2°
        (SetCoverPositionAndAngle(position=60, angle=50), "07 28 16 4a"),
    ],
)
async def test_a5_38_08_blinds(gateway, module, instruction, expected):
    """A command to one actuator asks for its new status (SSF=0), so the position is reported."""
    assert await sent(gateway, module, "A5-38-08", instruction) == expected


@pytest.mark.parametrize(
    ("start", "end", "angle", "p2"),
    [
        # -90° = 45 steps of 2° with the sign bit (0x80): 0xad
        (-90, 90, 0, "ad"),
        (-90, 90, 50, "00"),
        (-90, 90, 100, "2d"),
        (90, -90, 0, "2d"),
        (-180, 180, 100, "5a"),
    ],
)
async def test_a5_38_08_blinds_angle_in_the_configured_range(
    gateway, module, start, end, angle, p2
):
    instruction = SetCoverPositionAndAngle(position=60, angle=angle)
    config = {"start_angle": start, "end_angle": end}

    assert (
        await sent(gateway, module, "A5-38-08", instruction, config) == f"07 28 {p2} 4a"
    )


async def test_a5_38_08_blinds_angle_without_a_scale_is_refused(gateway, module):
    instruction = SetCoverPositionAndAngle(position=60, angle=50)

    with pytest.raises(ValueError, match="start_angle and end_angle"):
        await sent(
            gateway,
            module,
            "A5-38-08",
            instruction,
            {"start_angle": 30, "end_angle": 30},
        )
    assert module.sent_telegrams == []


async def test_a5_38_08_blinds_without_a_position_is_refused(gateway, module):
    """Command 7 has no value for "keep the position": 0 would open the blind fully."""
    with pytest.raises(ValueError):
        await sent(gateway, module, "A5-38-08", SetCoverPositionAndAngle(angle=50))
    assert module.sent_telegrams == []


# --- Eltako dimmers (A5-38-08.ELTAKO) --------------------------------------------------------
# DB2 dimming value 0...100 %, DB1 dimming speed (0 = the dimmer's own, 1 fastest ... 255
# slowest), DB0: LRN (bit 3), lock (bit 2), on/off (bit 0)


@pytest.mark.parametrize(
    ("instruction", "config", "expected"),
    [
        pytest.param(CentralDim(dim_value=50), None, "02 32 01 09", id="on_50"),
        pytest.param(
            CentralDim(dim_value=50),
            {"ramp_mode": "hardware"},
            "02 32 00 09",
            id="dimmer_speed",
        ),
        pytest.param(
            CentralDim(dim_value=50, ramp_time=10), None, "02 32 0a 09", id="speed_10"
        ),
        pytest.param(CentralDimOff(), None, "02 00 00 08", id="off"),
        pytest.param(
            CentralDim(dim_value=50, switch_on=False), None, "02 32 01 08", id="dim_off"
        ),
    ],
)
async def test_eltako_dimmer(gateway, module, instruction, config, expected):
    assert (
        await sent(gateway, module, "A5-38-08.ELTAKO", instruction, config) == expected
    )


@pytest.mark.parametrize(
    ("eep", "instruction", "expected"),
    [
        # Eltako FSR switching actuators: central command switching, as A5-38-08 command 1
        ("A5-38-08.ELTAKO.FSR", CentralSwitch(switch_on=True), "01 00 00 09"),
        ("A5-38-08.ELTAKO.FSR", CentralSwitch(switch_on=False), "01 00 00 08"),
        # Eltako FSUD: dims as the other Eltako dimmers
        ("A5-38-08.ELTAKO.FSUD", CentralDim(dim_value=50), "02 32 01 09"),
        ("A5-38-08.ELTAKO.FSUD", CentralDimOff(), "02 00 00 08"),
        # the dimmers' light also takes the switching command, as the generic dimmer's does
        ("A5-38-08.ELTAKO", CentralSwitch(switch_on=True), "01 00 00 09"),
        ("A5-38-08.ELTAKO.FSUD", CentralSwitch(switch_on=False), "01 00 00 08"),
    ],
)
async def test_eltako_switch_and_fsud(gateway, module, eep, instruction, expected):
    assert await sent(gateway, module, eep, instruction) == expected


# --- Eltako roller shutters (A5-3F-7F.ELTAKO.FSB) -------------------------------------------
# DB2 runtime in s, DB1 direction (0 stop, 1 up, 2 down), DB0: LRN (bit 3)


@pytest.mark.parametrize(
    ("instruction", "config", "expected"),
    [
        pytest.param(OpenCover(), None, "00 3c 01 08", id="open_60s"),
        pytest.param(CloseCover(), None, "00 3c 02 08", id="close_60s"),
        pytest.param(
            OpenCover(), {"max_travel_time": 30.0}, "00 1e 01 08", id="open_30s"
        ),
        pytest.param(StopCover(), None, "00 00 00 08", id="stop"),
    ],
)
async def test_eltako_fsb(gateway, module, instruction, config, expected):
    assert (
        await sent(gateway, module, "A5-3F-7F.ELTAKO.FSB", instruction, config)
        == expected
    )


# --- D2-05 blinds control (all channels: CHN 15) ---------------------------------------------
# CMD 1: POS (bits 1...7), ANG (bits 9...15, 127 = do not change), REPO, LOCK, CHN, CMD


@pytest.mark.parametrize(
    ("instruction", "expected"),
    [
        (OpenCover(), "00 7f 00 f1"),
        (CloseCover(), "64 7f 00 f1"),
        # 60 % open = 40 % (0x28) down on the wire
        (SetCoverPositionAndAngle(position=60, angle=20), "28 14 00 f1"),
        (StopCover(), "f2"),
        (QueryCoverPositionAndAngle(), "f3"),
        # VERT 60 s in 10 ms (6000), ROT 0.5 s in 10 ms (50), alarm action 7 (no change)
        (
            SetCoverParameters(vertical_run_time=60, rotation_time=0.5),
            "17 70 32 07 f5",
        ),
        (
            SetCoverParameters(vertical_run_time=32.55, rotation_time=0),
            "0c b7 00 07 f5",
        ),
        # 0x7fff and 0xff: do not change
        (SetCoverParameters(), "7f ff ff 07 f5"),
    ],
)
async def test_d2_05(gateway, module, instruction, expected):
    assert await sent(gateway, module, "D2-05-00", instruction) == expected


# --- D2-01 switching and dimming actuators -----------------------------------------------------
# CMD 1: CMD (bits 4...7), DV (bits 8...10), I/O (bits 11...15, 0x1E = all), OV (bits 17...23)
# CMD 3: CMD, I/O; CMD 6: CMD, qu (bit 10, 1 = power), I/O


@pytest.mark.parametrize(
    ("instruction", "expected"),
    [
        (SetActuatorOutput(output_value=100), "01 1e 64"),
        (SetActuatorOutput(output_value=0), "01 1e 00"),
        (SetActuatorOutput(output_value=40, dim_mode=2), "01 5e 28"),
        # the entity of the second channel: I/O 1
        (SetActuatorOutput(output_value=100, entity="ch2_switch"), "01 01 64"),
        (QueryActuatorStatus(), "03 1e"),
    ],
)
async def test_d2_01(gateway, module, instruction, expected):
    assert await sent(gateway, module, "D2-01-12", instruction) == expected


@pytest.mark.parametrize(
    ("instruction", "expected"),
    [
        (QueryActuatorMeasurement(), "06 1e"),
        (QueryActuatorMeasurement(query_power=True), "06 3e"),
    ],
)
async def test_d2_01_measurement_query(gateway, module, instruction, expected):
    # D2-01-0B: one channel, with metering
    assert await sent(gateway, module, "D2-01-0B", instruction) == expected


async def test_command_to_a_channel_of_the_device_is_sent(gateway, module):
    # D2-05-01: four channels; CHN (bits 4...7 of the last byte) is the channel, 0-based
    sent_data = await sent(
        gateway,
        module,
        "D2-05-01",
        SetCoverPositionAndAngle(position=100, entity="ch3_cover"),
    )

    assert int(sent_data.split()[-1], 16) >> 4 == 2


async def test_command_to_an_entity_the_product_does_not_have_is_refused(
    gateway, module
):
    gateway.add_device(
        DEVICE,
        DeviceType(
            manufacturer=None,
            model="One channel only",
            eep=EEP("D2-01-12"),
            absent_entities=frozenset({"ch2_switch"}),
        ),
    )

    with pytest.raises(ValueError, match="has no entity 'ch2_switch'"):
        await gateway.send_instruction(
            DEVICE, SetActuatorOutput(output_value=100, entity="ch2_switch")
        )

    assert module.sent_telegrams == []


@pytest.mark.parametrize(
    ("eep", "instruction", "message"),
    [
        pytest.param(
            "D2-01-12",
            QueryActuatorMeasurement(),
            "No entity of device .* takes query_actuator_measurement",
            id="action_of_no_entity",
        ),
        pytest.param(
            "D2-01-00",
            SetActuatorOutput(output_value=100, entity="ch2_switch"),
            "has no entity 'ch2_switch'",
            id="channel_the_device_does_not_have",
        ),
        pytest.param(
            "D2-01-12",
            SetActuatorOutput(output_value=100, entity="light"),
            "has no entity 'light'",
            id="unknown_entity",
        ),
        pytest.param(
            "D2-01-12",
            SetActuatorOutput(output_value=100, entity="ch1_error_level"),
            "'ch1_error_level' of device .* does not take set_actuator_output",
            id="entity_without_the_action",
        ),
        pytest.param(
            "A5-38-08",
            CentralDim(dim_value=50, entity="cover"),
            "'cover' of device .* does not take central_dim",
            id="other_entity_of_the_profile",
        ),
    ],
)
async def test_command_to_no_entity_that_takes_it_is_refused(
    gateway, module, eep, instruction, message
):
    gateway.add_device(DEVICE, DeviceType.generic(EEP(eep)))

    with pytest.raises(ValueError, match=message):
        await gateway.send_instruction(DEVICE, instruction)

    assert module.sent_telegrams == []


async def test_d2_01_stop_dimming_sends_output_value_not_applicable(gateway, module):
    assert (
        await sent(
            gateway,
            module,
            "D2-01-12",
            SetActuatorOutput(output_value=127, dim_mode=ActuatorDimMode.STOP),
        )
        == "01 9e 7f"
    )


@pytest.mark.parametrize(
    ("output_value", "dim_mode", "message"),
    [
        # 101...126 and DV 5...7: "not used"; beyond: outside the fields (7 and 3 bits)
        (101, 0, "output_value"),
        (126, 0, "output_value"),
        (128, 0, "output_value"),
        (-1, 0, "output_value"),
        (50, 5, "dim_mode"),
        (50, 7, "dim_mode"),
        (50, -1, "dim_mode"),
    ],
)
def test_set_actuator_output_refuses_values_the_profile_does_not_use(
    output_value, dim_mode, message
):
    with pytest.raises(ValueError, match=message):
        SetActuatorOutput(output_value=output_value, dim_mode=dim_mode)


async def test_d2_01_is_sent_to_the_device(gateway, module):
    """D2-01 actuators are addressed by destination, from the shared sender (the base ID)."""
    await sent(gateway, module, "D2-01-12", SetActuatorOutput(output_value=100))

    assert module.sent_telegrams[-1].destination == DEVICE


# --- D2-20-02 fan control ---------------------------------------------------------------------
# MT (bit 7, 0 = fan control), RSR (bits 10...11), RS (bits 12...15), FS (bits 24...31)


@pytest.mark.parametrize(
    ("instruction", "expected"),
    [
        # room size and its reference: 3 and 15 = no change
        (SetFanSpeed(fan_speed=50), "00 3f 00 32"),
        (SetFanSpeed(fan_speed=253, room_size_reference=0, room_size=2), "00 02 00 fd"),
    ],
)
async def test_d2_20_02(gateway, module, instruction, expected):
    assert await sent(gateway, module, "D2-20-02", instruction) == expected


async def test_d2_01_dimmer_is_dimmed_through_its_light(gateway, module):
    # D2-01-16: two dimmed channels; channel 2 to 40 % with dim timer 1: I/O 1
    assert (
        await sent(
            gateway,
            module,
            "D2-01-16",
            SetActuatorOutput(output_value=40, dim_mode=1, entity="ch2_light"),
        )
        == "01 21 28"
    )


@pytest.mark.parametrize(
    ("eep", "entity", "entity_type"),
    [
        pytest.param("D2-01-00", "light", EntityType.DIMMER, id="dimmer"),
        pytest.param("D2-01-16", "ch2_light", EntityType.DIMMER, id="two_dimmers"),
        pytest.param("D2-01-01", "switch", EntityType.SWITCH, id="switch"),
    ],
)
def test_d2_01_output_is_a_light_or_a_switch(eep, entity, entity_type):
    entities = {e.id: e for e in EEP_SPECIFICATIONS[EEP(eep)].entities}

    assert entities[entity].entity_type is entity_type
    assert Action.SET_ACTUATOR_OUTPUT in entities[entity].actions


@pytest.mark.parametrize(
    ("eep", "entity", "expected"),
    [
        # I/O 0: channel 1, and 0x1E: all channels
        pytest.param("D2-01-0F", "switch", "01 00 64", id="only_channel"),
        pytest.param("D2-01-00", "light", "01 00 64", id="only_dimmer"),
        pytest.param("D2-01-0F", "", "01 1e 64", id="device_with_one_channel"),
        pytest.param("D2-01-12", "ch1_switch", "01 00 64", id="first_of_two"),
        pytest.param("D2-01-12", "ch2_switch", "01 01 64", id="second_of_two"),
        pytest.param("D2-01-12", "", "01 1e 64", id="device_with_two_channels"),
    ],
)
async def test_d2_01_channel_of_an_instruction(gateway, module, eep, entity, expected):
    instruction = SetActuatorOutput(output_value=100, entity=entity)

    assert await sent(gateway, module, eep, instruction) == expected


def test_only_types_with_several_channels_number_them():
    for eep, spec in EEP_SPECIFICATIONS.items():
        ids = {entity.id for entity in spec.entities}
        if any(entity_id.startswith("ch1_") for entity_id in ids):
            assert any(entity_id.startswith("ch2_") for entity_id in ids), eep


def test_every_encoder_has_an_entity_that_takes_its_action():
    for eep, spec in EEP_SPECIFICATIONS.items():
        actions = {action for entity in spec.entities for action in entity.actions}
        assert set(spec.encoders) <= actions, eep
