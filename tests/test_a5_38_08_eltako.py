"""Tests for the Eltako variants of A5-38-08: the relays, the RPS confirmations of relays and dimmers, and the twilight switch of the FHD60SB."""

import asyncio

from fake_esp3 import settle
import pytest

from enocean_async import EEP, EURID, Observable, Observation, SendLearnTelegram
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.action import Action
from enocean_async.semantics.instructions.central_command import CentralSwitch

SENDER = EURID("01:02:03:04")
RELAY = EEP("A5-38-08.ELTAKO.FSR")
DIMMER = EEP("A5-38-08.ELTAKO")
TWILIGHT_SWITCH = EEP("A5-38-08.ELTAKO.TF")

# the RPS confirmation of the Eltako telegram list: 0x70 on, 0x50 off
ON = 0x70
OFF = 0x50


def rps(data: int) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER)


def values(eep: EEP, telegram: ERP1Telegram) -> dict:
    message = EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


async def observe(eep: EEP, telegram: ERP1Telegram) -> dict[str, object]:
    """Decode a telegram and return the observations of the profile's observers by entity."""
    spec = EEP_SPECIFICATIONS[eep]
    observations: list[Observation] = []
    message = EEPHandler(spec).decode(telegram)
    for observer in spec.create_observers(SENDER, observations.append):
        observer.observe(message)
    await asyncio.sleep(0)  # observers emit on the event loop
    return {o.entity: v for o in observations for v in o.values.values()}


async def observe_all(eep: EEP, telegram: ERP1Telegram) -> dict[str, dict]:
    """Decode a telegram and return all values of the profile's observations, by entity."""
    spec = EEP_SPECIFICATIONS[eep]
    observations: list[Observation] = []
    message = EEPHandler(spec).decode(telegram)
    for observer in spec.create_observers(SENDER, observations.append):
        observer.observe(message)
    await asyncio.sleep(0)
    return {o.entity: o.values for o in observations}


# --- confirmations ------------------------------------------------------------------------


@pytest.mark.parametrize("eep", [RELAY, DIMMER], ids=["relay", "dimmer"])
@pytest.mark.parametrize(("data", "on"), [(ON, True), (OFF, False)], ids=["on", "off"])
def test_confirmation_gives_the_switch_state(eep: EEP, data: int, on: bool):
    decoded = values(eep, rps(data))

    assert set(decoded) == {Observable.SWITCH_STATE}
    assert decoded[Observable.SWITCH_STATE] is on


@pytest.mark.parametrize("eep", [RELAY, DIMMER], ids=["relay", "dimmer"])
def test_any_other_rps_telegram_gives_nothing(eep: EEP):
    # every data byte but 0x70 and 0x50, among them a release (0x00), which Eltako never sends
    decoded = [
        data for data in range(256) if data not in (ON, OFF) and values(eep, rps(data))
    ]

    assert decoded == []


@pytest.mark.parametrize(
    ("eep", "entity"),
    [(RELAY, "switch"), (DIMMER, "light")],
    ids=["relay", "dimmer"],
)
async def test_confirmation_is_observed_on_the_state_entity(eep: EEP, entity: str):
    assert await observe(eep, rps(ON)) == {entity: True}


@pytest.mark.parametrize(
    "eep", [DIMMER, EEP("A5-38-08.ELTAKO.FSUD")], ids=["dimmer", "fsud"]
)
async def test_dimmer_reports_no_cover_for_a_blinds_command(eep: EEP):
    # the status of command 7 of the generic profile (blinds): position 50, angle 0°,
    # FUNC 0, PAF set (DB0.1), data telegram (DB0.3)
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes([0x07, 0x32, 0x00, 0x0A]), SENDER)
    assert Observable.POSITION in values(EEP("A5-38-08"), telegram)

    assert Observable.POSITION not in values(eep, telegram)
    assert await observe(eep, telegram) == {}


@pytest.mark.parametrize(
    ("data", "on", "output_value"),
    [
        pytest.param("02320009", True, 50.0, id="on_at_50"),
        # off, with the value it dims to when switched on
        pytest.param("02320008", False, 50.0, id="off_keeps_its_value"),
    ],
)
async def test_dimmer_status_is_observed_on_the_light(data, on, output_value):
    observed = await observe_all(
        DIMMER, ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    )

    assert observed["light"] == {
        Observable.SWITCH_STATE: on,
        Observable.OUTPUT_VALUE: output_value,
    }


async def test_dimmer_below_its_minimum_is_still_on():
    """With min_brightness 20 %, a device brightness of 10 % is 0 % of the light, but on."""
    spec = EEP_SPECIFICATIONS[DIMMER]
    observations: list[Observation] = []
    status = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("020A0009"), SENDER)
    message = EEPHandler(spec).decode(status, {"min_brightness": 20.0})
    for observer in spec.create_observers(SENDER, observations.append):
        observer.observe(message)
    await asyncio.sleep(0)

    light = next(o.values for o in observations if o.entity == "light")
    assert light == {Observable.SWITCH_STATE: True, Observable.OUTPUT_VALUE: 0.0}


async def test_generic_dimmer_status_is_observed_on_the_light():
    # CMD 2, EDIM 50 %, ramp 0, DB0: LRN data, EDIMR relative, SW off
    status = ERP1Telegram(RORG.RORG_4BS, bytes([0x02, 50, 0x00, 0x0C]), SENDER)

    observed = await observe_all(EEP("A5-38-08"), status)

    assert observed["light"] == {
        Observable.SWITCH_STATE: False,
        Observable.OUTPUT_VALUE: 50.0,
    }


def test_dimmer_status_telegram_is_decoded_as_before():
    # the Eltako telegram list: 0x02, dimming value in %, 0x00, 0x09 (on) or 0x08 (off)
    status = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("02320009"), SENDER)

    assert values(DIMMER, status) == {
        Observable.OUTPUT_VALUE: 50.0,
        Observable.SWITCH_STATE: True,
        Observable.DIMMER_OUTPUT: 50.0,
    }


@pytest.mark.parametrize(
    ("data", "output_value", "dimmer_output"),
    [
        ("020A0009", 0.0, 10.0),  # below min_brightness
        ("02140009", 0.0, 20.0),
        ("02320009", 50.0, 50.0),
        ("02500009", 100.0, 80.0),
        ("025A0009", 100.0, 90.0),  # above max_brightness
    ],
)
def test_output_value_is_clamped_to_min_and_max_brightness(
    data: str, output_value: float, dimmer_output: float
):
    status = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    config = {"min_brightness": 20.0, "max_brightness": 80.0}

    message = EEPHandler(EEP_SPECIFICATIONS[DIMMER]).decode(status, config)

    assert message.values[Observable.OUTPUT_VALUE].value == output_value
    assert message.values[Observable.DIMMER_OUTPUT].value == dimmer_output


@pytest.mark.parametrize(("edim", "output_value"), [(10, 0.0), (50, 50.0), (90, 100.0)])
def test_output_value_of_the_generic_dimmer_is_clamped(edim: int, output_value: float):
    # CMD=2, EDIM in %, ramp 0, EDIMR=1 (relative), SW=1
    data = bytes([0x02, edim, 0x00, 0x0D])
    status = ERP1Telegram(RORG.RORG_4BS, data, SENDER)
    config = {"min_brightness": 20.0, "max_brightness": 80.0}

    message = EEPHandler(EEP_SPECIFICATIONS[EEP("A5-38-08")]).decode(status, config)

    assert message.values[Observable.OUTPUT_VALUE].value == output_value


# --- relay variant ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "data"),
    [
        # the example of the Eltako telegram list: on, not locked
        pytest.param(CentralSwitch(switch_on=True), "01000009", id="on"),
        pytest.param(CentralSwitch(switch_on=False), "01000008", id="off"),
        pytest.param(CentralSwitch(switch_on=True, lock=True), "0100000D", id="locked"),
    ],
)
def test_relay_switching_command(command: CentralSwitch, data: str):
    spec = EEP_SPECIFICATIONS[RELAY]
    message = spec.encoders[Action.CENTRAL_SWITCH](command, {})
    message.sender = SENDER

    assert EEPHandler(spec).encode(message).telegram_data == bytes.fromhex(data)


def test_relay_is_a_switch_without_dimmer_settings():
    spec = EEP_SPECIFICATIONS[RELAY]
    entities = {e.id: e for e in spec.entities}

    assert set(entities) == {"switch", "learn_telegram"}
    assert entities["switch"].observables == frozenset({Observable.SWITCH_STATE})
    assert entities["switch"].actions == frozenset({Action.CENTRAL_SWITCH})
    assert set(spec.encoders) == {Action.CENTRAL_SWITCH}
    assert set(spec.telegrams) == {1}
    assert spec.learn_telegram_payload == bytes.fromhex("E0400D80")
    assert not spec.uses_addressed_sending


def test_relay_ignores_a_dimmer_status_telegram():
    status = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex("02320009"), SENDER)

    assert values(RELAY, status) == {}


@pytest.mark.parametrize("model", ["FSR61", "FSR61NP", "FSR61LN", "FSR61-8", "FLC61NP"])
def test_relay_is_listed(model: str):
    device_type = DEVICE_TYPES[f"ELTAKO/{model}"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == RELAY


# --- twilight switch of the FHD60SB -------------------------------------------------------

# An FHD60SB sent its twilight switch from a sender ID of its own: 01 00 00 09 when it got
# dark, 01 00 00 08 when it got bright, after the learn telegram E0 40 0D 80.


def fourbs(data: str) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)


@pytest.mark.parametrize(
    ("data", "day"),
    [
        pytest.param("01000009", False, id="dark"),
        pytest.param("01000008", True, id="bright"),
    ],
)
async def test_captured_twilight_switch_of_an_fhd60sb(data: str, day: bool):
    # the switch is on when it is dark
    assert await observe(TWILIGHT_SWITCH, fourbs(data)) == {"daylight": day}


def test_twilight_switch_ignores_the_unlock_telegram():
    # Eltako telegram list, page T-11: DB0 0x28 unlocks, it is not a switching state
    assert values(TWILIGHT_SWITCH, fourbs("01000028")) == {}


def test_twilight_switch_ignores_a_dimming_telegram():
    assert values(TWILIGHT_SWITCH, fourbs("02320009")) == {}


def test_twilight_switch_is_a_binary_sensor():
    (entity,) = EEP_SPECIFICATIONS[TWILIGHT_SWITCH].entities

    assert entity.id == "daylight"
    assert entity.entity_type.value == "binary"


def test_captured_teach_in_of_the_twilight_switch_names_a5_38_08():
    # the same learn telegram as the Eltako dimmers and relays: learning mode takes it for the
    # dimmer, so the catalog entry ELTAKO/FHD60SB/A5-38-08 is chosen by hand
    teach_in = FourBSTeachInTelegram.from_erp1(fourbs("E0400D80"))

    assert teach_in.eep == EEP("A5-38-08", Manufacturer.ELTAKO)


# --- at the gateway -----------------------------------------------------------------------


async def test_relay_is_taught_in_switched_and_confirms(gateway, module):
    states: list[tuple[str, object]] = []
    gateway.add_observation_callback(
        lambda o: (
            states.append((o.entity, o.values[Observable.SWITCH_STATE]))
            if o.device == SENDER and Observable.SWITCH_STATE in o.values
            else None
        )
    )
    gateway.add_device(SENDER, DEVICE_TYPES["ELTAKO/FSR61"])

    await gateway.send_instruction(SENDER, SendLearnTelegram())
    await gateway.send_instruction(SENDER, CentralSwitch(switch_on=True))
    module.receive(rps(ON))
    await settle()

    assert [t.telegram_data.hex() for t in module.sent_telegrams] == [
        "e0400d80",
        "01000009",
    ]
    assert states == [("switch", True)]
