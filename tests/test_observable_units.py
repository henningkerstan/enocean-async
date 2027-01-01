"""Tests that the units of the observables are spelled as Home Assistant spells them.

An integration can then take ``Observable.unit`` as the native unit of a sensor. Home Assistant
checks the unit of a sensor with a device class against its list, character by character: e.g.
"μg/m³" with the Greek mu (U+03BC), not the micro sign (U+00B5), and "L/s", not "l/s".
"""

import random

import pytest

from enocean_async import EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")

# the units as Home Assistant's constants spell them (homeassistant/const.py)
HOME_ASSISTANT_UNITS = {
    "°C",  # UnitOfTemperature.CELSIUS
    "K",  # UnitOfTemperature.KELVIN
    "%",  # PERCENTAGE
    "ppm",  # CONCENTRATION_PARTS_PER_MILLION
    "ppb",  # CONCENTRATION_PARTS_PER_BILLION
    "μg/m³",  # CONCENTRATION_MICROGRAMS_PER_CUBIC_METER
    "lx",  # LIGHT_LUX
    "hPa",  # UnitOfPressure.HPA
    "mm",  # UnitOfPrecipitationDepth.MILLIMETERS
    "V",  # UnitOfElectricPotential.VOLT
    "m/s",  # UnitOfSpeed.METERS_PER_SECOND
    "°",  # DEGREE
    "Wh",  # UnitOfEnergy.WATT_HOUR
    "W",  # UnitOfPower.WATT
    "m³",  # UnitOfVolume.CUBIC_METERS
    "L/s",  # UnitOfVolumeFlowRate.LITERS_PER_SECOND
    "dBm",  # SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    "s",  # UnitOfTime.SECONDS
}

# units for which Home Assistant has no device class, so it does not check them
WITHOUT_DEVICE_CLASS = {
    "g",  # acceleration
    "1/s",  # counter_rate
    "m",  # remaining_lifetime: UnitOfTime.MONTHS, which the device class duration does not take
}


@pytest.mark.parametrize(
    "observable",
    [o for o in Observable if o.unit is not None],
    ids=lambda o: o.value,
)
def test_unit_is_spelled_as_home_assistant_spells_it(observable: Observable):
    assert observable.unit in HOME_ASSISTANT_UNITS | WITHOUT_DEVICE_CLASS


def _telegrams():
    for eep, spec in EEP_SPECIFICATIONS.items():
        for cmd, telegram in spec.telegrams.items():
            if spec.cmd_size and cmd >= 1 << spec.cmd_size:
                continue  # selected by an extended command ID, which decoding does not evaluate yet
            yield pytest.param(eep, cmd, telegram, id=f"{eep}-{cmd}")


@pytest.mark.parametrize(("eep", "cmd", "telegram"), list(_telegrams()))
def test_values_are_in_the_unit_of_their_observable(eep, cmd, telegram):
    """Random telegrams of every profile give values in Observable.unit, as Observation carries no unit."""
    spec = EEP_SPECIFICATIONS[eep]
    observable_of_field = {
        f.id: f.observable
        for t in [*spec.telegrams.values(), *spec.other_rorg_telegrams.values()]
        for f in t.datafields
        if f.observable is not None
    }
    rng = random.Random(f"{eep}-{cmd}")
    for _ in range(100):
        erp1 = ERP1Telegram(RORG(eep.rorg), rng.randbytes(telegram.byte_size), SENDER)
        if spec.cmd_size:
            total = 8 * telegram.byte_size
            offset = (
                spec.cmd_offset if spec.cmd_offset >= 0 else total + spec.cmd_offset
            )
            erp1.set_bitstring_raw_value(offset, spec.cmd_size, cmd)

        message = EEPHandler(spec).decode(erp1)

        for observable, value in message.values.items():
            assert (value.unit or None) == observable.unit, (observable, value)
        for field_id, value in message.field_values.items():
            observable = observable_of_field[field_id]
            assert (value.unit or None) == observable.unit, (observable, value)
