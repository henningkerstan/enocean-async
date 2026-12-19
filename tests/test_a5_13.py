"""Tests for A5-13-01 (weather station) and its Eltako variant for the FWS61, and A5-13-07."""

import asyncio

from fake_esp3 import FakeESP3Module, install
import pytest

from enocean_async import EEP, EURID, Gateway, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
GENERIC = EEP("A5-13-01")
FWS61 = EEP("A5-13-01", Manufacturer.ELTAKO)

# the examples of the Eltako telegram list for the FWS61: dawn 0x7A, temperature 0x2C and 0x6F,
# wind 0x55, rain 0x1A and no rain 0x18; sun west 0x44, the second telegram always ends in 0x28
RAIN = "7A2C551A"
NO_RAIN = "7A6F5518"
SUN = "44221128"
# the same as RAIN, with the day/night bit set (night)
NIGHT = "7A2C551E"


def telegram(data: str) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)


async def observe(eep: EEP, data: str) -> dict[str, object]:
    """Decode a telegram and return the observations of the profile's observers by entity."""
    spec = EEP_SPECIFICATIONS[eep]
    observations: list[Observation] = []
    message = EEPHandler(spec).decode(telegram(data))
    for factory in spec.observers:
        factory(SENDER, observations.append).decode(message)
    await asyncio.sleep(0)  # observers emit on the event loop
    return {o.entity: v for o in observations for v in o.values.values()}


# --- weather station telegram -------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "temperature", "rain"),
    [
        pytest.param(RAIN, -19.3, True, id="rain"),
        pytest.param(NO_RAIN, 12.2, False, id="no_rain"),
    ],
)
async def test_fws61_weather_station_telegram(
    data: str, temperature: float, rain: bool
):
    assert await observe(FWS61, data) == {
        "dawn": pytest.approx(478.4, abs=0.05),
        "temperature": pytest.approx(temperature, abs=0.05),
        "wind_speed": pytest.approx(23.3, abs=0.05),
        "rain": rain,
    }


async def test_fws61_reports_no_day_or_night():
    assert "day_night" not in await observe(FWS61, NIGHT)
    assert "day_night" not in {e.id for e in EEP_SPECIFICATIONS[FWS61].entities}


@pytest.mark.parametrize(
    ("data", "day"),
    [
        pytest.param(RAIN, True, id="day"),
        pytest.param(NIGHT, False, id="night"),
    ],
)
async def test_generic_profile_reports_day_or_night(data: str, day: bool):
    observations = await observe(GENERIC, data)

    assert observations["day_night"] is day
    assert observations["dawn"] == pytest.approx(477.95, abs=0.005)  # 0...999 lx


@pytest.mark.parametrize(
    ("data", "entity", "value"),
    [
        pytest.param("00000018", "temperature", -40.0, id="lowest_temperature"),
        pytest.param("00FF0018", "temperature", 80.0, id="highest_temperature"),
        pytest.param("0000FF18", "wind_speed", 70.0, id="highest_wind_speed"),
        pytest.param("FF000018", "dawn", 1000.0, id="brightest_dawn"),
    ],
)
async def test_fws61_ends_of_the_scales(data: str, entity: str, value: float):
    assert (await observe(FWS61, data))[entity] == pytest.approx(value)


# --- sun intensity telegram ---------------------------------------------------------------


@pytest.mark.parametrize("eep", [GENERIC, FWS61], ids=["generic", "fws61"])
async def test_sun_intensity_of_each_direction(eep: EEP):
    assert await observe(eep, SUN) == {
        "sun_west": pytest.approx(40000.0),
        "sun_south": pytest.approx(20000.0),
        "sun_east": pytest.approx(10000.0),
    }


async def test_weather_station_telegram_gives_no_sun_intensity():
    observations = await observe(FWS61, RAIN)

    assert not {"sun_west", "sun_south", "sun_east"} & set(observations)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("00000038", id="date_telegram"),
        pytest.param("00000048", id="time_telegram"),
        pytest.param("4C080D80", id="teach_in_telegram"),
    ],
)
async def test_other_telegrams_are_ignored(data: str):
    assert await observe(FWS61, data) == {}


# --- device catalog and teach-in ----------------------------------------------------------


def test_fws61_is_listed():
    device_type = DEVICE_TYPES["ELTAKO/FWS61"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == FWS61


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    await gateway.start_learning(timeout=5)
    yield gateway
    await gateway.stop()


async def test_fws61_teach_in_selects_the_eltako_variant(gateway, module):
    taught_in: list[tuple[EURID, EEP]] = []
    gateway.add_device_taught_in_callback(
        lambda address, eep: taught_in.append((address, eep))
    )

    # the FWS61's teach-in in the Eltako telegram list
    module.receive(telegram("4C080D80"))
    await asyncio.sleep(0.05)

    assert taught_in == [(SENDER, FWS61)]


# --- A5-13-07: wind sensor, wind speeds in mph (0...255 for 1...199.9 mph) given in m/s -----

MPH = 0.44704  # m/s
A5_13_07 = EEP("A5-13-07")


@pytest.mark.parametrize(
    ("data", "average_mph", "maximum_mph", "direction", "battery_low"),
    [
        pytest.param("0F000008", 1.0, 1.0, 0.0, False, id="calm_north"),
        pytest.param(
            "0B80FF09", 1 + 128 * 198.9 / 255, 199.9, 270.0, True, id="gusts_west"
        ),
        pytest.param("F0000008", 1.0, 1.0, 22.5, False, id="unused_bits_ignored"),
    ],
)
async def test_a5_13_07_wind_sensor(
    data: str,
    average_mph: float,
    maximum_mph: float,
    direction: float,
    battery_low: bool,
):
    assert await observe(A5_13_07, data) == {
        "wind_speed": pytest.approx(average_mph * MPH),
        "wind_speed_maximum": pytest.approx(maximum_mph * MPH),
        "wind_direction": direction,
        "battery_low": battery_low,
    }


@pytest.mark.parametrize(
    ("data", "point", "degrees"),
    [
        pytest.param("00000008", "NNE", 22.5, id="first"),
        pytest.param("01000008", "NE", 45.0, id="second"),
        pytest.param("07000008", "S", 180.0, id="south"),
        pytest.param("0E000008", "NNW", 337.5, id="second_to_last"),
        pytest.param("FF000008", "N", 0.0, id="last_unused_bits_ignored"),
    ],
)
def test_a5_13_07_wind_direction_in_degrees(data: str, point: str, degrees: float):
    message = EEPHandler(EEP_SPECIFICATIONS[A5_13_07]).decode(telegram(data))

    assert message.decoded["WD"].value == point
    assert message.values[Observable.WIND_DIRECTION].value == degrees
    assert message.values[Observable.WIND_DIRECTION].unit == "°"
    # the two wind speeds share their observable, so it has no single value
    assert Observable.WIND_SPEED not in message.values


# --- A5-13-08: rain sensor, rainfall = count × 0.6875 mm × (1 ± correction) -----------------

A5_13_08 = EEP("A5-13-08")


# DB3.6 = sign of the correction, DB3.5...0 = correction (0...39 for 0...3.9 %),
# DB2...DB1 = drop count, DB0.0 = battery low
@pytest.mark.parametrize(
    ("data", "rainfall", "battery_low"),
    [
        # the example of the profile: count 10, correction +2.6 %
        pytest.param("5A000A08", 7.05375, False, id="example_of_the_profile"),
        pytest.param("2703E809", 1000 * 0.6875 * 0.961, True, id="negative_correction"),
        pytest.param("00000008", 0.0, False, id="no_rain"),
        pytest.param("40FFFF08", 65535 * 0.6875, False, id="highest_count"),
        pytest.param("DA000A08", 7.05375, False, id="unused_bit_ignored"),
    ],
)
async def test_a5_13_08_rainfall(data: str, rainfall: float, battery_low: bool):
    assert await observe(A5_13_08, data) == {
        "precipitation": pytest.approx(rainfall),
        "battery_low": battery_low,
    }


def test_a5_13_08_reserved_correction_gives_no_rainfall():
    message = EEPHandler(EEP_SPECIFICATIONS[A5_13_08]).decode(telegram("28000A08"))

    assert Observable.PRECIPITATION not in message.values
    assert message.values[Observable.BATTERY_LOW].value is False


def test_a5_13_08_rainfall_is_in_mm():
    message = EEPHandler(EEP_SPECIFICATIONS[A5_13_08]).decode(telegram("5A000A08"))

    assert message.values[Observable.PRECIPITATION].unit == "mm"
