"""Tests for the Eltako variant of D5-00-01 (FFKB, FTKB): the contact and the 4BS voltages."""

import asyncio

from fake_esp3 import install, settle
import pytest

from enocean_async import EEP, EURID, Gateway, Observation
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")
ELTAKO = EEP("D5-00-01", Manufacturer.ELTAKO)

# the voltage telegram of the Eltako telegram list: DB3 energy storage, DB2 battery, 0..5 V as
# 0..255; DB0 with the LRN bit set (data telegram)
VOLTAGES = (RORG.RORG_4BS, "C8800008")


async def observe(rorg: RORG, data: str) -> dict[str, object]:
    """Decode a telegram and return the observations of the profile's observers by entity."""
    spec = EEP_SPECIFICATIONS[ELTAKO]
    observations: list[Observation] = []
    message = EEPHandler(spec).decode(ERP1Telegram(rorg, bytes.fromhex(data), SENDER))
    for observer in spec.create_observers(SENDER, observations.append):
        observer.observe(message)
    await asyncio.sleep(0)  # observers emit on the event loop
    return {o.entity: v for o in observations for v in o.values.values()}


@pytest.mark.parametrize(
    ("data", "is_open"),
    [
        pytest.param("08", True, id="open"),
        pytest.param("09", False, id="closed"),
    ],
)
async def test_contact_is_read_as_by_d5_00_01(data: str, is_open: bool):
    assert await observe(RORG.RORG_1BS, data) == {"contact_state": is_open}


async def test_voltage_telegram_gives_both_voltages():
    assert await observe(*VOLTAGES) == {
        "energy_storage_voltage": pytest.approx(3.92, abs=0.005),
        "battery_voltage": pytest.approx(2.51, abs=0.005),
    }


@pytest.mark.parametrize(
    ("data", "energy_storage", "battery"),
    [
        pytest.param("00000008", 0.0, 0.0, id="lowest"),
        pytest.param("FFFF0008", 5.0, 5.0, id="highest"),
    ],
)
async def test_voltages_span_0_to_5_v(data: str, energy_storage: float, battery: float):
    assert await observe(RORG.RORG_4BS, data) == {
        "energy_storage_voltage": pytest.approx(energy_storage),
        "battery_voltage": pytest.approx(battery),
    }


async def test_voltage_telegram_is_no_contact_state():
    # the lowest bit of DB3 (0xC8 even, 0xC9 odd) is no contact
    assert "contact_state" not in await observe(RORG.RORG_4BS, "C9800008")


async def test_contact_telegram_gives_no_voltage():
    observed = await observe(RORG.RORG_1BS, "08")

    assert "battery_voltage" not in observed
    assert "energy_storage_voltage" not in observed


def test_profile_has_the_contact_and_both_voltages():
    entities = {e.id for e in EEP_SPECIFICATIONS[ELTAKO].entities}

    assert entities == {"contact_state", "battery_voltage", "energy_storage_voltage"}


def test_generic_profile_reads_no_voltages():
    assert EEP_SPECIFICATIONS[EEP("D5-00-01")].other_rorg_telegrams == {}


@pytest.mark.parametrize(
    ("model", "eep"),
    [
        pytest.param("FFKB", ELTAKO, id="ffkb"),
        pytest.param("FTKB", ELTAKO, id="ftkb"),
        # the telegram list names the voltage telegram for the FTKB-rw and FFKB only
        pytest.param("FTK", EEP("D5-00-01"), id="ftk"),
    ],
)
def test_catalog_entry_uses_its_profile(model: str, eep: EEP):
    assert DEVICE_TYPES[f"ELTAKO/{model}"].eep == eep


ENTITIES = ("contact_state", "battery_voltage", "energy_storage_voltage")


async def receive_as_ffkb(
    monkeypatch, *telegrams: tuple[RORG, str]
) -> dict[str, object]:
    """Send telegrams through a gateway to an FFKB and return its last value per entity."""
    module = install(monkeypatch)
    gateway = Gateway("/dev/null")
    await gateway.start(auto_reconnect=False)
    observed: dict[str, object] = {}
    try:

        def collect(observation: Observation) -> None:
            if observation.entity in ENTITIES:
                observed.update(
                    {observation.entity: v for v in observation.values.values()}
                )

        gateway.add_observation_callback(collect)
        gateway.add_device(SENDER, DEVICE_TYPES["ELTAKO/FFKB"])
        for rorg, data in telegrams:
            module.receive(ERP1Telegram(rorg, bytes.fromhex(data), SENDER))
        await settle()
    finally:
        await gateway.stop()
    return observed


async def test_gateway_reports_the_contact_and_both_voltages(monkeypatch):
    observed = await receive_as_ffkb(monkeypatch, VOLTAGES, (RORG.RORG_1BS, "09"))

    assert observed == {
        "contact_state": False,
        "energy_storage_voltage": pytest.approx(3.92, abs=0.005),
        "battery_voltage": pytest.approx(2.51, abs=0.005),
    }


async def test_gateway_takes_a_4bs_telegram_without_the_lrn_bit_as_teach_in(
    monkeypatch,
):
    # DB0 bit 3 (LRN) = 0 marks a 4BS teach-in, which the gateway does not decode as data
    assert await receive_as_ffkb(monkeypatch, (RORG.RORG_4BS, "C8800000")) == {}


# --- Eltako FFKB, captured from a device on 2026-12-08 -------------------------------------

# An FFKB sent, status 0x00 on all: the learn telegram 1BS 0x00 when its inner button was pressed
# and the voltage telegram on release; 0x09 closed, 0x08 open, each slow change twice, about 3.1 s
# apart; once a voltage telegram without a button press, in the same rhythm.


async def test_captured_telegrams_of_an_ffkb_through_the_gateway(monkeypatch):
    observed = await receive_as_ffkb(
        monkeypatch, (RORG.RORG_4BS, "A8A80008"), (RORG.RORG_1BS, "08")
    )

    assert observed == {
        "contact_state": True,
        "energy_storage_voltage": pytest.approx(3.29, abs=0.005),
        "battery_voltage": pytest.approx(3.29, abs=0.005),
    }


async def test_captured_voltage_telegram_of_an_ffkb_without_a_button_press(monkeypatch):
    observed = await receive_as_ffkb(monkeypatch, (RORG.RORG_4BS, "9F9F0008"))

    assert observed == {
        "energy_storage_voltage": pytest.approx(3.12, abs=0.005),
        "battery_voltage": pytest.approx(3.12, abs=0.005),
    }


async def test_captured_learn_telegram_of_an_ffkb_reports_nothing(monkeypatch):
    assert await receive_as_ffkb(monkeypatch, (RORG.RORG_1BS, "00")) == {}
