"""Tests for D2-06-01 (multisensor window handle)."""

import asyncio

from fake_esp3 import FakeESP3Module, settle
import pytest

from enocean_async import EEP, EURID, Gateway, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.message import EEPMessage
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

HANDLE = EURID("01:02:03:04")
SPEC = EEP_SPECIFICATIONS[EEP("D2-06-01")]

# offset and size of each field of the sensor values, and its value for "not supported"
FIELDS = {
    "burglary": (8, 4, 0xF),
    "protection": (12, 4, 0xF),
    "handle": (16, 4, 0xF),
    "window": (20, 4, 0xF),
    "right": (24, 4, 0xF),
    "left": (28, 4, 0xF),
    "motion": (32, 4, 0xF),
    "vacation": (36, 4, 0xF),
    "temperature": (40, 8, 0xFF),
    "humidity": (48, 8, 0xFF),
    "illumination": (56, 16, 0xFFFF),
    "battery": (72, 5, 20),  # every handle has it
}


def sensor_values(**fields: int) -> ERP1Telegram:
    """A message 0x00 with the given raw values; the handle does not support the others."""
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes(10), HANDLE)
    for name, (offset, size, missing) in FIELDS.items():
        telegram.set_bitstring_raw_value(offset, size, fields.get(name, missing))
    return telegram


def vld(data: str) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_VLD, bytes.fromhex(data), HANDLE)


def decode(telegram: ERP1Telegram) -> EEPMessage:
    return EEPHandler(SPEC).decode(telegram)


def observe(*telegrams: ERP1Telegram) -> list[tuple[str, Observable, object]]:
    """What the observers of the profile report for the telegrams."""
    reported: list[tuple[str, Observable, object]] = []

    def collect(observation: Observation) -> None:
        reported.extend(
            (observation.entity, observable, value)
            for observable, value in observation.values.items()
        )

    async def run() -> None:
        observers = SPEC.create_observers(HANDLE, collect)
        for telegram in telegrams:
            message = decode(telegram)
            for observer in observers:
                observer.observe(message)
        await asyncio.sleep(0)
        for observer in observers:
            observer.stop()

    asyncio.run(run())
    return reported


def test_bit_order() -> None:
    """A message written out by hand, so that the offsets do not only match themselves.

    Burglary alarm 1, protection 0, handle 2 (down), window 1, right 0, left 1 (pressed),
    motion 1, vacation 0, temperature 125, humidity 90, illumination 500, battery 10.
    """
    telegram = vld("00102101107D5A01F450")

    assert sorted(observe(telegram)) == [
        ("battery_level", Observable.BATTERY_LEVEL, pytest.approx(50)),
        ("burglary_alarm", Observable.TAMPER_DETECTED, True),
        ("button_left", Observable.BUTTON_EVENT, "press_start"),
        ("humidity", Observable.HUMIDITY, pytest.approx(45)),
        ("illumination", Observable.ILLUMINATION, pytest.approx(500)),
        ("motion", Observable.MOTION, True),
        ("protection_plus_alarm", Observable.TAMPER_DETECTED, False),
        ("temperature", Observable.TEMPERATURE, pytest.approx(20)),
        ("window_state", Observable.WINDOW_STATE, "closed"),
    ]


def test_features_that_are_not_supported_report_nothing() -> None:
    assert observe(sensor_values()) == [
        ("battery_level", Observable.BATTERY_LEVEL, pytest.approx(100))
    ]


@pytest.mark.parametrize(
    ("raw", "state"), [(1, "tilted"), (2, "closed"), (3, "open"), (4, "open")]
)
def test_handle_position_is_the_window_state(raw: int, state: str) -> None:
    message = decode(sensor_values(handle=raw))
    assert message.values[Observable.WINDOW_STATE].value == state


@pytest.mark.parametrize("raw", [0, 5, 0xD, 0xE, 0xF])
def test_handle_position_without_window_state(raw: int) -> None:
    message = decode(sensor_values(handle=raw))
    assert Observable.WINDOW_STATE not in message.values


@pytest.mark.parametrize(
    ("field", "entity", "observable"),
    [
        ("burglary", "burglary_alarm", Observable.TAMPER_DETECTED),
        ("protection", "protection_plus_alarm", Observable.TAMPER_DETECTED),
        ("motion", "motion", Observable.MOTION),
    ],
)
def test_detectors(field: str, entity: str, observable: Observable) -> None:
    def reported(raw: int) -> list[tuple[str, Observable, object]]:
        return [
            r for r in observe(sensor_values(**{field: raw})) if r[0] != "battery_level"
        ]

    assert reported(0) == [(entity, observable, False)]
    assert reported(1) == [(entity, observable, True)]
    for raw in (2, 0xD, 0xE, 0xF):
        assert reported(raw) == []


@pytest.mark.parametrize(
    ("field", "raw", "observable", "expected", "unit"),
    [
        ("temperature", 0, Observable.TEMPERATURE, -20, "°C"),
        ("temperature", 250, Observable.TEMPERATURE, 60, "°C"),
        ("humidity", 0, Observable.HUMIDITY, 0, "%"),
        ("humidity", 200, Observable.HUMIDITY, 100, "%"),
        ("illumination", 0, Observable.ILLUMINATION, 0, "lx"),
        ("illumination", 60000, Observable.ILLUMINATION, 60000, "lx"),
        ("battery", 0, Observable.BATTERY_LEVEL, 0, "%"),
        ("battery", 20, Observable.BATTERY_LEVEL, 100, "%"),
    ],
)
def test_ends_of_the_scales(
    field: str, raw: int, observable: Observable, expected: float, unit: str
) -> None:
    value = decode(sensor_values(**{field: raw})).values[observable]
    assert value.value == pytest.approx(expected)
    assert value.unit == unit


@pytest.mark.parametrize(
    ("field", "raws", "observable"),
    [
        ("temperature", (251, 254, 255), Observable.TEMPERATURE),
        ("humidity", (201, 254, 255), Observable.HUMIDITY),
        # 60001 is "over range"
        ("illumination", (60001, 65534, 65535), Observable.ILLUMINATION),
        ("battery", (21, 31), Observable.BATTERY_LEVEL),
    ],
)
def test_values_that_are_no_measurement(
    field: str, raws: tuple[int, ...], observable: Observable
) -> None:
    for raw in raws:
        assert observable not in decode(sensor_values(**{field: raw})).values


@pytest.mark.parametrize(
    ("field", "entity"), [("left", "button_left"), ("right", "button_right")]
)
def test_short_press_is_a_click(field: str, entity: str) -> None:
    """A message for another reason in between ("no change") does not end the press."""
    reported = observe(*(sensor_values(**{field: raw}) for raw in (1, 0, 2, 0)))

    assert [r for r in reported if r[0] != "battery_level"] == [
        (entity, Observable.BUTTON_EVENT, "press_start"),
        (entity, Observable.BUTTON_EVENT, "single_press"),
    ]


def test_tilt_sensor_and_vacation_mode_are_only_decoded() -> None:
    telegram = sensor_values(window=2, vacation=1)
    message = decode(telegram)

    assert message.decoded["WS"].value == "Tilted"
    assert message.decoded["V"].value == "Switched on at the handle"
    assert [r[0] for r in observe(telegram)] == ["battery_level"]


@pytest.mark.parametrize(
    ("data", "decoded"),
    [
        (
            "10A004B03C",
            {"VMR": "On", "HCCR": "Off", "BLCR": "On", "SUIR": 1200, "VBIR": 60},
        ),
        ("200000000300000102", {"PON": 3, "ALL": 258}),
        ("21000000010000000200000003", {"HMC": 1, "HMO": 2, "HMT": 3}),
        ("22FFFFFFFF", {"WT": 0xFFFFFFFF}),
        ("230000000400000005", {"BRP": 4, "BLP": 5}),
    ],
)
def test_configuration_and_log_are_only_decoded(data: str, decoded: dict) -> None:
    message = decode(vld(data))

    assert {field: value.value for field, value in message.decoded.items()} == decoded
    assert observe(vld(data)) == []


def test_command_to_the_handle_is_ignored() -> None:
    assert decode(vld("8040000000")).decoded == {}


async def test_handle_gets_the_entities_it_reports(
    gateway: Gateway, module: FakeESP3Module
) -> None:
    def entity_ids() -> set[str]:
        return {entity.id for entity in gateway.device_spec(HANDLE).entities}

    gateway.add_device(HANDLE, DEVICE_TYPES["EEP/D2-06-01"])
    observations: list[Observation] = []
    gateway.add_observation_callback(observations.append)
    before = entity_ids()
    assert {"window_state", "battery_level"} <= before

    module.receive(sensor_values(handle=2, burglary=0, motion=0, left=0))
    await settle()
    # a supported button shows only when it is pressed
    assert entity_ids() - before == {"burglary_alarm", "motion"}
    assert {"burglary_alarm", "motion"} <= {o.entity for o in observations}

    module.receive(sensor_values(handle=2, burglary=0, motion=0, left=1))
    await settle()
    assert entity_ids() - before == {"burglary_alarm", "motion", "button_left"}
    assert [o.values for o in observations if o.entity == "button_left"] == [
        {Observable.BUTTON_EVENT: "press_start"}
    ]
