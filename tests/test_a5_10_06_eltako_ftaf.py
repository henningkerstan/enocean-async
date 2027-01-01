"""Tests for the Eltako variant of A5-10-06 with a night setback (FTAF, FTR65HS)."""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
FTAF = EEP("A5-10-06.ELTAKO.FTAF")
SPEC = EEP_SPECIFICATIONS[FTAF]
FTAF55ED = DEVICE_TYPES["ELTAKO/FTAF55ED"]

# Eltako's telegram list, page T-13: data byte 3 is the night setback, 0 to 5 K in steps of 1 K
KELVIN_OF_CODE = {0x00: 0, 0x06: 1, 0x0C: 2, 0x13: 3, 0x19: 4, 0x1F: 5}


def status(data: str) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)


def rps(data: int) -> ERP1Telegram:
    return ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER)


def values(telegram: ERP1Telegram) -> dict:
    message = EEPHandler(SPEC).decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


async def observe(telegram: ERP1Telegram) -> dict[str, dict[Observable, object]]:
    """Decode a telegram and return what the profile's observers report, by entity."""
    observations: list[Observation] = []
    message = EEPHandler(SPEC).decode(telegram)
    for observer in SPEC.create_observers(SENDER, observations.append):
        observer.observe(message)
    await asyncio.sleep(0)  # observers emit on the event loop
    return {o.entity: o.values for o in observations}


# --- the status telegram --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "set_point", "temperature"),
    [
        # captured on 2026-12-16 from an Eltako temperature controller with a display, an FTAF55ED
        # by its send behaviour (a status every 10 minutes, a set point within 50 s); its set
        # point was turned to 23 °C and then to 24.5 °C, which the 8 bits give as 22.9 and 24.5 °C
        pytest.param("009C620F", 24.47, 24.63, id="captured_status"),
        pytest.param("0092630F", 22.90, 24.47, id="captured_set_to_23"),
        pytest.param("009C630F", 24.47, 24.47, id="captured_set_to_24_5"),
    ],
)
async def test_captured_telegram_is_observed_as_users_get_it(
    data: str, set_point: float, temperature: float
):
    observed = await observe(status(data))
    # the gateway passes on no observation of an entity the product does not have
    of_the_ftaf55ed = {
        entity: values
        for entity, values in observed.items()
        if entity not in FTAF55ED.absent_entities
    }

    assert of_the_ftaf55ed == {
        "temperature_setpoint": {
            Observable.TEMPERATURE_SETPOINT: pytest.approx(set_point, abs=0.01)
        },
        "temperature": {Observable.TEMPERATURE: pytest.approx(temperature, abs=0.01)},
    }
    # the older models of the telegram list get the night setback of data byte 3
    assert observed["night_setback"] == {Observable.NIGHT_SETBACK: 0}


@pytest.mark.parametrize(("code", "kelvin"), KELVIN_OF_CODE.items())
def test_night_setback_is_whole_kelvin(code: int, kelvin: int):
    decoded = values(status(f"{code:02X}9C630F"))

    assert decoded[Observable.NIGHT_SETBACK] == kelvin


def test_night_setback_code_not_in_the_list_gives_no_value():
    """Every byte but the six codes: the set point and temperature are still reported."""
    reported = [
        code
        for code in range(256)
        if code not in KELVIN_OF_CODE
        and Observable.NIGHT_SETBACK in values(status(f"{code:02X}9C630F"))
    ]
    decoded = values(status("019C630F"))

    assert reported == []
    assert set(decoded) == {Observable.TEMPERATURE_SETPOINT, Observable.TEMPERATURE}


@pytest.mark.parametrize(
    ("data", "set_point", "temperature"),
    [
        pytest.param("0000FF0F", 0.0, 0.0, id="lower_end_of_both_scales"),
        pytest.param("00FF000F", 40.0, 40.0, id="upper_end_of_both_scales"),
    ],
)
def test_set_point_and_temperature_as_in_the_ftr_variant(
    data: str, set_point: float, temperature: float
):
    decoded = values(status(data))

    assert decoded[Observable.TEMPERATURE_SETPOINT] == pytest.approx(set_point)
    assert decoded[Observable.TEMPERATURE] == pytest.approx(temperature)


# --- the confirmation of the contact ------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "on"), [(0x70, True), (0x50, False)], ids=["on", "off"]
)
async def test_confirmation_is_observed_as_the_heating(data: int, on: bool):
    assert values(rps(data)) == {Observable.SWITCH_STATE: on}
    assert await observe(rps(data)) == {"heating": {Observable.SWITCH_STATE: on}}


def test_any_other_rps_telegram_gives_nothing():
    decoded = [
        data for data in range(256) if data not in (0x70, 0x50) and values(rps(data))
    ]

    assert decoded == []


# --- the variant of the FTR family ---------------------------------------------------------


def test_ftr_variant_keeps_ignoring_data_byte_3():
    message = EEPHandler(
        EEP_SPECIFICATIONS[EEP("A5-10-06", Manufacturer.ELTAKO)]
    ).decode(status("1F9C630F"))

    assert Observable.NIGHT_SETBACK not in message.values
