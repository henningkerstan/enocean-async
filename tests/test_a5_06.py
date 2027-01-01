"""Tests for A5-06 (light sensors): the supply voltage beside the illumination."""

import asyncio

import pytest

from enocean_async import EEP, EURID, Observable, Observation
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")


def decode(eep: EEP, data: str) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    return EEPHandler(EEP_SPECIFICATIONS[eep]).decode(telegram).values


async def observe(eep: EEP, data: str) -> dict[str, object]:
    """Decode a telegram and return the observations of the profile's observers by entity."""
    spec = EEP_SPECIFICATIONS[eep]
    observations: list[Observation] = []
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    message = EEPHandler(spec).decode(telegram)
    for observer in spec.create_observers(SENDER, observations.append):
        observer.observe(message)
    await asyncio.sleep(0)  # observers emit on the event loop
    return {o.entity: v for o in observations for v in o.values.values()}


@pytest.mark.parametrize("eep", ["A5-06-01", "A5-06-02", "A5-06-05"])
@pytest.mark.parametrize(
    ("svc", "voltage"),
    [
        pytest.param("00", 0.0, id="0_V"),
        pytest.param("83", 131 * 5.1 / 255, id="2.62_V"),
        pytest.param("FF", 5.1, id="5.1_V"),
    ],
)
def test_supply_voltage_over_the_whole_byte(eep: str, svc: str, voltage: float):
    values = decode(EEP(eep), f"{svc}000008")

    assert values[Observable.VOLTAGE].value == pytest.approx(voltage)
    assert values[Observable.VOLTAGE].unit == "V"


@pytest.mark.parametrize(
    ("svc", "voltage"),
    [
        pytest.param("00", 0.0, id="0_V"),
        pytest.param("83", 131 * 5.0 / 250, id="2.62_V"),
        pytest.param("FA", 5.0, id="5.0_V"),
    ],
)
def test_supply_voltage_of_a5_06_03(svc: str, voltage: float):
    values = decode(EEP("A5-06-03"), f"{svc}000008")

    assert values[Observable.VOLTAGE].value == pytest.approx(voltage)


@pytest.mark.parametrize("eep", ["A5-06-01", "A5-06-02", "A5-06-03", "A5-06-05"])
def test_entities_with_a_supply_voltage(eep: str):
    spec = EEP_SPECIFICATIONS[EEP(eep)]

    assert [entity.id for entity in spec.entities] == ["supply_voltage", "illumination"]


# DB3 0x83 (2.62 V) as an Eltako FMS55ESB sent it on 2026-12-10, set to A5-06-02 and A5-06-03
@pytest.mark.parametrize(
    ("eep", "data"),
    [
        pytest.param("A5-06-01", "83000008", id="A5-06-01"),
        pytest.param("A5-06-02", "83001208", id="A5-06-02_captured_from_an_fms55esb"),
        pytest.param("A5-06-03", "831C8008", id="A5-06-03_captured_from_an_fms55esb"),
        pytest.param("A5-06-05", "83000008", id="A5-06-05"),
    ],
)
async def test_supply_voltage_is_reported_on_its_entity(eep: str, data: str):
    observed = await observe(EEP(eep), data)

    assert observed.keys() == {"supply_voltage", "illumination"}
    assert observed["supply_voltage"] == pytest.approx(2.62)


async def test_reserved_supply_voltage_of_a5_06_03_reports_illumination_only():
    assert (await observe(EEP("A5-06-03"), "FB1C8008")).keys() == {"illumination"}


def test_a5_06_04_has_no_supply_voltage():
    # DB3 is the ambient temperature; the profile gives an energy storage level instead.
    spec = EEP_SPECIFICATIONS[EEP("A5-06-04")]

    assert Observable.VOLTAGE not in decode(EEP("A5-06-04"), "83000009")
    assert "supply_voltage" not in [entity.id for entity in spec.entities]


def test_eltako_variant_reads_db3_as_illumination_not_as_voltage():
    eltako = EEP("A5-06-01", Manufacturer.ELTAKO)
    spec = EEP_SPECIFICATIONS[eltako]

    assert Observable.VOLTAGE not in decode(eltako, "3200000F")
    assert [entity.id for entity in spec.entities] == ["illumination"]
