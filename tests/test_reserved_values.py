"""Tests for raw values outside the valid range of a field: they are no measurement and give no value."""

import pytest

from enocean_async import EEP, EURID, Action, Observable, SetCoverPositionAndAngle
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")

LRN = (28, 1)  # LRN bit of a 4BS telegram: 1 = data telegram


def decode(
    eep: str, fields: dict[tuple[int, int], int], config: dict | None = None
) -> dict:
    """Values of a 4BS data telegram with the given fields, keyed by (offset, size)."""
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes(4), SENDER)
    for (offset, size), value in {LRN: 1, **fields}.items():
        telegram.set_bitstring_raw_value(offset, size, value)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram, config)
    return {observable: value.value for observable, value in message.values.items()}


# --- fields with a valid range narrower than their size (generic rule) ------------------

HUM = (8, 8)
TMP = (16, 8)
TSN = (30, 1)


@pytest.mark.parametrize(("raw", "humidity"), [(0, 0.0), (125, 50.0), (250, 100.0)])
def test_humidity_in_the_valid_range(raw: int, humidity: float):
    """A5-04-01: humidity 0...250 for 0...100 %."""
    values = decode("A5-04-01", {HUM: raw, TMP: 125, TSN: 1})

    assert values[Observable.HUMIDITY] == pytest.approx(humidity)


@pytest.mark.parametrize("raw", [251, 255])
def test_humidity_outside_the_valid_range_gives_no_humidity(raw: int):
    values = decode("A5-04-01", {HUM: raw, TMP: 125, TSN: 1})

    assert Observable.HUMIDITY not in values
    assert values[Observable.TEMPERATURE] == pytest.approx(20.0)


@pytest.mark.parametrize(("raw", "temperature"), [(250, 0.0), (0, 40.0)])
def test_inverted_temperature_in_the_valid_range(raw: int, temperature: float):
    """A5-10-18: temperature 250...0 for 0...40 °C."""
    values = decode("A5-10-18", {(16, 8): raw})

    assert values[Observable.TEMPERATURE] == pytest.approx(temperature)


@pytest.mark.parametrize("raw", [251, 255])
def test_inverted_temperature_outside_the_valid_range_gives_no_temperature(raw: int):
    values = decode("A5-10-18", {(16, 8): raw})

    assert Observable.TEMPERATURE not in values


@pytest.mark.parametrize("eep", ["A5-10-1B", "A5-10-1E"])
@pytest.mark.parametrize(
    ("raw", "lux"), [(0, 0.0), (125, 500.0), (250, 1000.0), (251, None)]
)
def test_illumination_beside_the_supply_voltage(eep: str, raw: int, lux: float | None):
    """A5-10-1B and 1E: supply voltage in DB3, illumination 0...250 for 0...1000 lx in DB2
    (251: over range)."""
    values = decode(eep, {(0, 8): 200, (8, 8): raw, (16, 8): 125})

    assert values[Observable.VOLTAGE] == pytest.approx(4.0)
    assert values.get(Observable.ILLUMINATION) == (
        None if lux is None else pytest.approx(lux)
    )


@pytest.mark.parametrize("eep", ["A5-06-03", "A5-07-03"])
@pytest.mark.parametrize(
    ("raw", "reported"), [(1000, True), (1001, False), (1023, False)]
)
def test_illumination_of_ten_bits(eep: str, raw: int, reported: bool):
    """A5-06-03 and A5-07-03: illumination 0...1000 lx in 10 bits."""
    values = decode(eep, {(8, 10): raw})

    assert (Observable.ILLUMINATION in values) == reported


@pytest.mark.parametrize(("raw", "lux"), [(0, 0.0), (500, 500.0), (1000, 1000.0)])
def test_illumination_of_a5_06_03_is_one_lux_per_step(raw: int, lux: float):
    values = decode("A5-06-03", {(8, 10): raw})

    assert values[Observable.ILLUMINATION] == pytest.approx(lux)


@pytest.mark.parametrize(("raw", "reported"), [(100, True), (101, False), (255, False)])
def test_valve_position(raw: int, reported: bool):
    """A5-20-01: current valve position 0...100 %."""
    values = decode("A5-20-01", {(0, 8): raw})

    assert (Observable.VALVE_POSITION in values) == reported


# --- A5-38-08 central command: dimming (CMD 2) ------------------------------------------

CMD = (0, 8)
EDIM = (8, 8)
EDIMR = (29, 1)


@pytest.mark.parametrize(
    ("edim", "relative", "value"),
    [(255, 0, 100.0), (100, 1, 100.0), (101, 1, None), (255, 1, None)],
)
def test_dimming_value(edim: int, relative: int, value: float | None):
    """Absolute: 0...255; relative: 0...100, above is no dimming value."""
    values = decode("A5-38-08", {CMD: 2, EDIM: edim, EDIMR: relative})

    assert values.get(Observable.OUTPUT_VALUE) == value


@pytest.mark.parametrize(("edim", "value"), [(100, 100.0), (101, None), (255, None)])
def test_dimming_value_eltako(edim: int, value: float | None):
    """Eltako: always 0...100 %."""
    values = decode("A5-38-08.ELTAKO", {CMD: 2, EDIM: edim})

    assert values.get(Observable.OUTPUT_VALUE) == value
    assert values.get(Observable.DIMMER_OUTPUT) == value


# --- A5-38-08 central command: blinds (CMD 7) -------------------------------------------

P1 = (8, 8)
P2 = (16, 8)
FUNC = (24, 4)
PAF = (30, 1)


def blind_status(
    p1: int, p2: int, func: int = 0, paf: int = 1, config: dict | None = None
) -> dict:
    return decode("A5-38-08", {CMD: 7, P1: p1, P2: p2, FUNC: func, PAF: paf}, config)


def test_blind_status_with_position_and_angle():
    values = blind_status(40, 45)

    # P1 counts 0 = open, Observable.POSITION 100 = open
    assert values[Observable.POSITION] == 60
    assert values[Observable.ANGLE] == 100


@pytest.mark.parametrize("p1", [101, 255])
def test_blind_status_with_an_invalid_position_gives_no_position(p1: int):
    """Before, it was reported as 100 %."""
    assert Observable.POSITION not in blind_status(p1, 0)


@pytest.mark.parametrize(
    "p2",
    [
        pytest.param(46, id="above 90 degrees"),
        pytest.param(90, id="180 degrees"),
        pytest.param(0x80 | 10, id="negative"),
    ],
)
def test_blind_status_with_an_angle_outside_0_to_90_degrees_gives_no_angle(p2: int):
    values = blind_status(40, p2)

    assert Observable.ANGLE not in values
    assert values[Observable.POSITION] == 60


NEGATIVE = 0x80  # P2 bit 7: the sign of the angle; bits 6...0: the angle in 2° steps


@pytest.mark.parametrize(
    ("start", "end", "p2", "angle"),
    [
        # a slat range from -90° (0 %) to 90° (100 %)
        pytest.param(-90, 90, NEGATIVE | 45, 0, id="-90 of -90...90"),
        pytest.param(-90, 90, 0, 50, id="0 of -90...90"),
        pytest.param(-90, 90, 45, 100, id="90 of -90...90"),
        pytest.param(-90, 90, NEGATIVE | 46, None, id="-92 outside -90...90"),
        # the other way round: 90° at 0 %
        pytest.param(90, -90, 45, 0, id="90 of 90...-90"),
        pytest.param(90, -90, NEGATIVE | 45, 100, id="-90 of 90...-90"),
        # the whole range of the profile
        pytest.param(-180, 180, 90, 100, id="180 of -180...180"),
        pytest.param(-180, 180, NEGATIVE | 90, 0, id="-180 of -180...180"),
        pytest.param(-180, 180, 91, None, id="182 beyond the profile"),
        # no scale
        pytest.param(30, 30, 15, None, id="start and end equal"),
    ],
)
def test_blind_status_angle_in_the_configured_range(
    start: int, end: int, p2: int, angle: int | None
):
    values = blind_status(40, p2, config={"start_angle": start, "end_angle": end})

    assert values.get(Observable.ANGLE) == angle
    assert values[Observable.POSITION] == 60


@pytest.mark.parametrize(("start", "end"), [(0, 90), (-90, 90), (90, -90)])
def test_blind_status_angle_in_whole_percent_keeps_every_step(start: int, end: int):
    """An angle sent back as it was reported is the same 2° step again."""
    config = {"start_angle": start, "end_angle": end}
    encode = EEP_SPECIFICATIONS[EEP("A5-38-08")].encoders[
        Action.SET_COVER_POSITION_AND_ANGLE
    ]
    for degrees in range(min(start, end), max(start, end) + 1, 2):
        p2 = abs(degrees) // 2 | (NEGATIVE if degrees < 0 else 0)
        values = blind_status(40, p2, config=config)

        assert isinstance(values[Observable.POSITION], int)
        assert isinstance(values[Observable.ANGLE], int)
        instruction = SetCoverPositionAndAngle(
            position=values[Observable.POSITION], angle=values[Observable.ANGLE]
        )
        assert encode(instruction, config).raw["P2"] == p2


@pytest.mark.parametrize(
    ("func", "paf"),
    [
        pytest.param(5, 1, id="open for time"),
        pytest.param(0, 0, id="position and angle not available"),
    ],
)
def test_parameters_that_are_no_position_and_angle_give_none(func: int, paf: int):
    """P1 and P2 mean a position and an angle only in a status with both available."""
    values = blind_status(30, 20, func, paf)

    assert Observable.POSITION not in values
    assert Observable.ANGLE not in values
